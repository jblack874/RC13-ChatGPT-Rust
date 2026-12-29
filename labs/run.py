"""Run the isolated degree-two maximal cross-part census and review its output."""
import argparse
import filecmp
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

LAB = Path(__file__).resolve().parent
ROOT = LAB.parent
ITC = LAB / "itc"
sys.path[:0] = [str(LAB), str(ROOT)]
from harness import Run, sha256_file

REVIEW = [sys.executable, "-I", "-B", str(ITC / "review.py")]


def stream(run, cmd, output):
    """Stream the complete census without accumulating a second copy in RAM."""
    deadline = time.monotonic() + 900
    stderr = output.with_suffix(".stderr")
    with output.open("xb") as out, stderr.open("xb") as err, subprocess.Popen(
            cmd, cwd=ITC, stdin=subprocess.DEVNULL, stdout=out, stderr=err) as proc:
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("census timed out")
                try:
                    code = proc.wait(timeout=min(15, left))
                    break
                except subprocess.TimeoutExpired:
                    run.note(f"{output.name} in progress", proc.pid)
        except BaseException:
            proc.kill()
            proc.wait()
            raise
    if code:
        raise RuntimeError(f"census exit {code} " + stderr.read_text(errors="replace")[-1500:])
    if not output.stat().st_size:
        raise ValueError("empty census")
    return sha256_file(output)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--four", action="store_true", help="also check four parts")
    args = ap.parse_args()
    orders = [2, 3, 4] if args.four else [2, 3]
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="ITC_", dir=evidence))
    run = Run(folder)
    files = []
    details = {"scope": "L2 maximal cross-part graphs", "n": orders, "d": 2,
               "determinism": "two independent invocations of the same serial binary",
               "results": {}, "source": {}}
    target = folder / "build"
    exe = target / "release" / ("itc.exe" if os.name == "nt" else "itc")
    flags = ["--release", "--locked", "--offline", "--target-dir", str(target)]

    def build():
        for p in (Path(__file__), LAB / "harness.py", ITC / "review.py", ITC / "Cargo.toml",
                  ITC / "Cargo.lock", ITC / "src/main.rs", ROOT / "telemetry04.py"):
            details["source"][p.relative_to(ROOT).as_posix()] = sha256_file(p)
        details["rustc"] = run.command(["rustc", "-vV"]).strip()
        details["python"] = sys.version
        run.command(["cargo", "build", *flags], cwd=ITC)
        details["binary_sha256"] = sha256_file(exe)
        return True

    def native_tests():
        text = run.command(["cargo", "test", *flags], cwd=ITC)
        (folder / "tests.txt").write_text(text, encoding="utf-8")
        files.append("tests.txt")
        return "test result: ok." in text and "running 0 tests" not in text

    def kat():
        record = json.loads(run.command([exe, "kat"], checker=True))
        details["kat"] = record
        return record["checked"] == 23

    def four_block():
        pairs = [((0, 1), (6, 7)), ((2, 5), (10, 13)),
                 ((3, 4), (11, 12)), ((8, 9), (14, 15))]
        edges = folder / "blocks.txt"
        edges.write_text("".join(f"{i} {j}\n" for a,b in pairs for i in a for j in b),
                         encoding="ascii")
        files.append(edges.name)
        output = folder / "count.json"
        output.write_text(run.command([exe, "count", "4", "2", edges]), encoding="utf-8")
        files.append(output.name)
        record = json.loads(run.command(REVIEW + ["--count", "4", "2", edges, output],
                                        checker=True))
        details["fixture"] = record
        return record["checked"] == 1 and record["it"] == 50

    def panel(n):
        key = f"n{n}"
        primary = folder / (key + ".jsonl")
        repeat = folder / (key + "_repeat.jsonl")
        cmd = [exe, "census", str(n), "2"]
        report = details["results"][key] = {}

        def produce():
            report["first_sha256"] = stream(run, cmd, primary)
            files.append(primary.name)
            return True

        def replay():
            report["repeat_sha256"] = stream(run, cmd, repeat)
            if report["first_sha256"] != report["repeat_sha256"] or not filecmp.cmp(
                    primary, repeat, shallow=False):
                files.append(repeat.name)
                raise ValueError("serial outputs differ")
            return True

        def check():
            result = json.loads(run.command(REVIEW + [str(n), primary], checker=True,
                                            timeout=1800 if n == 4 else 300))
            with primary.open("rb") as raw:
                count = sum(1 for _ in raw)
            if (result["checked"] != count or result["n"] != n or result["d"] != 2
                    or sha256_file(primary) != report["first_sha256"]):
                raise ValueError("review coverage or input mismatch")
            report["review"] = result
            print("ITC_REVIEW", json.dumps({k: result[k] for k in
                  ("n", "d", "checked", "labeled", "regular", "min_it", "second_it", "extremal")}),
                  flush=True)
            return True

        run.gate(key+"-main", produce, needs=["fixture"])
        run.gate(key+"-repeat", replay, needs=[key+"-main"])
        run.gate(key+"-check", check, needs=[key+"-main"])

    run.gate("build", build)
    run.gate("rust-tests", native_tests, needs=["build"])
    run.gate("kat", kat, needs=["rust-tests"])
    run.gate("fixture", four_block, needs=["kat"])
    for n in orders:
        panel(n)
    run.gate("reconcile", lambda: sha256_file(exe) == details["binary_sha256"]
             and all(sha256_file(ROOT / name) == expected
                     for name, expected in details["source"].items()), needs=["build"])
    audit = run.finish(details, files=files)
    print("ITC COMPLETE", "PASS" if run.ok else "HOLD", audit.relative_to(ROOT),
          sha256_file(audit), flush=True)
    return 0 if run.ok else 1


if __name__ == "__main__":
    sys.exit(main())
