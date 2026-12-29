"""One-second host and process samples. CPU cores = process seconds / wall seconds.
RSS peaks are sampled working sets, not process lifetime high-water marks.
Only the runner and the currently registered native PID are observed.
"""
import ctypes as ct
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time


if os.name == "nt":
    # Use explicit widths so handles stay intact on 64-bit Windows.
    _k = ct.WinDLL("kernel32", use_last_error=True)
    _win_times = _k.GetSystemTimes
    _mem = _k.GlobalMemoryStatusEx
    _open = _k.OpenProcess
    _open.argtypes = [ct.c_uint32, ct.c_int, ct.c_uint32]
    _open.restype = ct.c_void_p
    _close = _k.CloseHandle
    _close.argtypes = [ct.c_void_p]
    _proc_times = _k.GetProcessTimes
    _proc_times.argtypes = [ct.c_void_p] + [ct.POINTER(ct.c_uint64)] * 4

    class _Counters(ct.Structure):
        _fields_ = ([("cb", ct.c_uint32), ("faults", ct.c_uint32)] +
                    [(key, ct.c_size_t) for key in (
                        "peak", "rss", "peak_paged", "paged", "peak_nonpaged",
                        "nonpaged", "pagefile", "peak_pagefile")])

    _proc_mem = _k.K32GetProcessMemoryInfo
    _proc_mem.argtypes = [ct.c_void_p, ct.POINTER(_Counters), ct.c_uint32]

    def _host():
        idle, kernel, user = (ct.c_uint64() for _ in range(3))
        if not _win_times(ct.byref(idle), ct.byref(kernel), ct.byref(user)):
            raise ct.WinError(ct.get_last_error())
        # MEMORYSTATUSEX begins with two DWORDs followed by seven DWORDLONGs.
        buf = (ct.c_uint64 * 8)()
        buf[0] = ct.sizeof(buf)
        if not _mem(ct.byref(buf)):
            raise ct.WinError(ct.get_last_error())
        return kernel.value + user.value, idle.value, buf[2] // (1 << 20)

    def _process(pid):
        handle = _open(0x0400 | 0x0010, False, pid)
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            t = [ct.c_uint64() for _ in range(4)]
            if not _proc_times(handle, *(ct.byref(x) for x in t)):
                raise ct.WinError(ct.get_last_error())
            m = _Counters()
            m.cb = ct.sizeof(m)
            if not _proc_mem(handle, ct.byref(m), m.cb):
                raise ct.WinError(ct.get_last_error())
            return t[0].value, (t[2].value+t[3].value)/10_000_000, m.rss
        finally:
            _close(handle)
else:
    def _host():
        with open("/proc/stat") as f:
            x = [int(i) for i in f.readline().split()[1:9]]
        with open("/proc/meminfo") as f:
            avail = next(int(line.split()[1]) for line in f if line.startswith("MemAvailable:"))
        return sum(x), x[3]+x[4], avail // 1024

    def _process(pid):
        # The comm field may contain spaces and closing parentheses.
        stat = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b") ", 1)[1].split()
        if stat[0] in (b"Z", b"X"):
            raise ProcessLookupError("PID exited")
        return (int(stat[19]), (int(stat[11])+int(stat[12]))/os.sysconf("SC_CLK_TCK"),
                int(stat[21])*os.sysconf("SC_PAGE_SIZE"))


class Monitor:
    def __init__(self, folder):
        self.folder = Path(folder)
        self._done = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="DEV04 counters", daemon=True)
        self._pid = None
        self._generation = 0
        self._latest = {}
        self._rows = []
        self._errors = {}
        self._previous = {}

    @property
    def latest(self):
        return self._latest.copy()

    def native(self, pid):
        with self._lock:
            if pid != self._pid:
                self._pid = pid
                self._generation += 1

    def start(self):
        self._thread.start()
        return self

    def _error(self, label, exc):
        key = f"{label}: {type(exc).__name__}: {exc}"[:180]
        if key not in self._errors and len(self._errors) >= 12:
            key = "other"
        self._errors[key] = self._errors.get(key, 0) + 1

    def _sample(self):
        row = {"utc": datetime.now(timezone.utc).isoformat()}
        try:
            total, idle, ram = _host()
            last = self._previous.get("host")
            self._previous["host"] = total, idle
            if last and total > last[0]:
                pct = 100 * (1 - (idle-last[1])/(total-last[0]))
                if 0 <= pct <= 100:
                    row.update(cpu_pct=round(pct, 2), available_MiB=ram)
                else:
                    self._error("host", ValueError("counter discontinuity"))
        except Exception as e:
            self._error("host", e)
        with self._lock:
            pid, seq = self._pid, self._generation
        for label, p, generation in (("python", os.getpid(), 0), ("native", pid, seq)):
            if p is None:
                continue
            try:
                born, seconds, rss = _process(p)
                now = time.monotonic()
                if label == "native":
                    with self._lock:
                        if seq != self._generation:
                            continue
                ident = (p, born, generation)
                old = self._previous.get(label)
                self._previous[label] = ident, now, seconds
                row[label+"_pid"] = p
                row[label+"_rss_MiB"] = round(rss/(1 << 20), 3)
                if old and old[0] == ident and now > old[1] and seconds >= old[2]:
                    row[label+"_cpu_cores"] = round((seconds-old[2])/(now-old[1]), 4)
            except Exception as e:
                self._error(label, e)
        return row

    def _run(self):
        self._sample()  # establish host and process baselines
        while not self._done.wait(1):
            try:
                row = self._sample()
                self._rows.append(row)
                self._latest = row if "cpu_pct" in row else {}
                with (self.folder / "telemetry.jsonl").open("a", encoding="utf-8") as f:
                    print(json.dumps(row), file=f)
            except Exception as e:
                self._error("logger", e)

    def stop(self):
        self._done.set()
        if self._thread.ident is not None:
            self._thread.join()
        def values(k):
            return [r[k] for r in self._rows if k in r]
        cpu = values("cpu_pct")
        result = dict(samples=len(cpu), errors=dict(self._errors),
                      mean_host_cpu=round(sum(cpu)/len(cpu), 3) if cpu else None,
                      peak_host_cpu=max(cpu, default=None),
                      min_available_MiB=min(values("available_MiB"), default=None),
                      scope="Host counters and sampled runner/native PID working sets only")
        for label in ("python", "native"):
            rss = values(label+"_rss_MiB")
            cores = values(label+"_cpu_cores")
            result[label+"_samples"] = len(rss)
            result[label+"_cpu_samples"] = len(cores)
            result[label+"_peak_rss_MiB"] = max(rss, default=None)
            result[label+"_peak_cpu_cores"] = max(cores, default=None)
        return result
