"""Run a bounded experiment with explicit dependencies and a private audit."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import time
import zipfile

try:
    import telemetry04
except ImportError:
    telemetry04 = None

CT = timezone(timedelta(hours=-6))
REQUIRED = {"RESULT.json", "gates.jsonl", "failures.jsonl", "progress.jsonl"}
MANIFEST = "SHA256.json"
MAX_BYTES = 512 << 20


def _require(value, reason):
    if not value:
        raise ValueError(reason)


def _stamp():
    t = datetime.now(timezone.utc)
    return {"utc": t.isoformat(), "ct_fixed": t.astimezone(CT).isoformat()}


def _encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False) + "\n"


def sha256_file(path):
    with Path(path).open("rb") as f:
        return _digest_stream(f)


def _names(names):
    seen = set()
    for name in names:
        _require(isinstance(name, str) and len(name) <= 512 and name.casefold() not in seen,
                 "invalid or duplicate audit name")
        for part in name.split("/"):
            _require(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*", part)
                     and not part.endswith(".")
                     and not re.fullmatch(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])", part.split(".")[0]),
                     "unsafe audit name")
        seen.add(name.casefold())


def _digest_stream(stream):
    h = sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()


def verify_zip(path):
    """Reopen without extraction. Verify membership, bytes and gate consistency."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        _names(names)
        _require(len(names) <= 4096 and REQUIRED | {MANIFEST} <= set(names),
                 "incomplete audit")
        _require(sum(i.file_size for i in z.infolist()) <= MAX_BYTES, "oversized audit")
        _require(all((i.external_attr >> 16) & 0o170000 in (0, 0o100000)
                     and i.filename == i.orig_filename for i in z.infolist()), "unsafe entry")
        manifest = json.loads(z.read(MANIFEST))
        _require(isinstance(manifest, dict) and set(manifest) == set(names) - {MANIFEST},
                 "manifest membership")
        for name, expected in manifest.items():
            with z.open(name) as f:
                _require(_digest_stream(f) == expected, "hash mismatch " + name)
        card = json.loads(z.read("RESULT.json"))
        failures = [json.loads(x) for x in z.read("failures.jsonl").splitlines()]
        gates = [json.loads(x) for x in z.read("gates.jsonl").splitlines()]
        _require(z.read("progress.jsonl").strip(), "missing progress")
    seen = {}
    bad = []
    for row in gates:
        name, state = row["gate"], row["status"]
        _require(name and name not in seen and state in ("BLOCKED", "PASS", "FAIL"),
                 "gate identity")
        ready = all(seen.get(n) == "PASS" for n in row["needs"])
        _require(ready == (state != "BLOCKED"), "prerequisite mismatch")
        if state == "FAIL":
            bad.append(name)
        seen[name] = state
    _require([f["gate"] for f in failures] == bad, "failure register mismatch")
    _require([f["id"] for f in failures] == list(range(1, len(bad)+1)), "failure numbering")
    status = "PASS" if seen and all(v == "PASS" for v in seen.values()) else "HOLD"
    _require(card["status"] == status and card["gates"] == seen, "decision mismatch")
    return card


def _append(path, data):
    with path.open("a", encoding="utf-8") as f:
        f.write(_encode(data))


class Run:
    """Synchronous coordinator. Only verified, explicitly named files enter the audit."""

    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        _require(not any(self.folder.iterdir()), "run folder must be empty")
        for name in REQUIRED - {"RESULT.json"}:
            (self.folder / name).touch(exist_ok=False)
        self.status = {}
        self.failures = 0
        self._active = None
        self._sealed = False
        self._start = time.monotonic()
        self._host = None
        self.note("start")

    @property
    def ok(self):
        return bool(self.status) and all(s == "PASS" for s in self.status.values())

    def note(self, message, pid=None):
        _require(not self._sealed, "run already sealed")
        data = dict(_stamp(), elapsed_s=round(time.monotonic()-self._start, 3),
                    gate=self._active, message=str(message), host_cpu_pct=None,
                    available_mib=None, process_cpu_s=None, rss_bytes=None,
                    process="child" if pid else "coordinator")
        if telemetry04 is not None:
            try:
                total, idle, data["available_mib"] = telemetry04._host()
                if self._host is not None and total > self._host[0]:
                    busy = 1 - (idle-self._host[1])/(total-self._host[0])
                    data["host_cpu_pct"] = round(100*busy, 2)
                self._host = total, idle
                _, data["process_cpu_s"], data["rss_bytes"] = telemetry04._process(pid or os.getpid())
            except (OSError, ValueError, IndexError, StopIteration):
                data["sample_incomplete"] = True
        _append(self.folder / "progress.jsonl", data)
        print(f"[{data['ct_fixed']}] {data['elapsed_s']}s {message}", flush=True)

    def command(self, args, *, cwd=None, timeout=300, checker=False):
        """Execute without a shell. A checker must describe actual accepted work."""
        _require(not self._sealed and timeout > 0, "closed run or invalid timeout")
        deadline = time.monotonic() + timeout
        with subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL) as proc:
            try:
                self.note("command started", proc.pid)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("command exceeded deadline")
                    try:
                        out, err = proc.communicate(timeout=min(remaining, 15))
                        break
                    except subprocess.TimeoutExpired:
                        self.note("command running", proc.pid)
            except BaseException:
                proc.kill()
                proc.communicate()
                raise
        self.note(f"command exit {proc.returncode}")
        if proc.returncode:
            tail = (err or out)[-2000:].decode("utf-8", errors="replace")
            raise RuntimeError(f"exit {proc.returncode} {tail}")
        text = out.decode("utf-8")
        if checker:
            record = json.loads(text)
            _require(isinstance(record, dict) and type(record.get("checked")) is int
                     and record["checked"] > 0 and record.get("verdict", "PASS") == "PASS"
                     and not record.get("failures") and not record.get("errors")
                     and record.get("status", "PASS") == "PASS", "checker produced no verified result")
            self.note(f"verified {record['checked']} items")
        return text

    def gate(self, name, fn, needs=()):
        _require(not self._sealed and self._active is None and isinstance(name, str)
                 and name and name not in self.status, "duplicate, nested or invalid gate")
        needs = [needs] if isinstance(needs, str) else list(needs)
        self._active = name
        t = time.monotonic()
        value, state = None, "BLOCKED"
        self.note(name + " starting")
        if all(self.status.get(n) == "PASS" for n in needs):
            try:
                result = fn()
                _require(result, "no positive evidence")
                value, state = result, "PASS"
            except Exception as exc:
                state = "FAIL"
                self.failures += 1
                error = (type(exc).__name__ + " " + str(exc))[:2500]
                _append(self.folder / "failures.jsonl", dict(_stamp(), id=self.failures,
                                                            gate=name, error=error))
                self.note(error)
        self.status[name] = state
        _append(self.folder / "gates.jsonl", dict(_stamp(), gate=name, status=state,
                                                 needs=needs, elapsed_s=time.monotonic()-t))
        self.note(name + " " + state)
        self._active = None
        return value

    def finish(self, details, files=()):
        _require(not self._sealed and self._active is None, "closed or active run")
        names = sorted(REQUIRED) + [Path(f).as_posix() for f in files]
        _names(names + [MANIFEST, "audit.zip", "audit.sha256"])
        card = dict(_stamp(), status="PASS" if self.ok else "HOLD", gates=self.status,
                    elapsed_s=time.monotonic()-self._start, details=details)
        self.note("closing evidence " + card["status"])
        self._sealed = True
        (self.folder / "RESULT.json").write_text(_encode(card), encoding="utf-8")
        audit = self.folder / "audit.zip"
        manifest = {}
        size = 0
        with zipfile.ZipFile(audit, "x", zipfile.ZIP_DEFLATED) as z:
            for name in names:
                p = self.folder / name
                _require(p.is_file() and p.resolve() == p, "missing or linked evidence " + name)
                size += p.stat().st_size
                _require(size <= MAX_BYTES, "audit too large")
                manifest[name] = sha256_file(p)
                z.write(p, name)
            z.writestr(MANIFEST, _encode(manifest))
        verify_zip(audit)
        (self.folder / "audit.sha256").write_text(sha256_file(audit) + "  audit.zip\n",
                                                  encoding="ascii")
        return audit
