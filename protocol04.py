"""Bounded, synchronous client for the persistent math04 process."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import json
from pathlib import Path
import subprocess

TIMEOUT = 45


def _request(cases):
    if not 1 <= len(cases) <= 512:
        raise ValueError("expected 1..512 cases")
    tokens = [str(len(cases))]
    for job in cases:
        n, anchors, edges = job["n"], job["anchors"], job["edges"]
        if (type(n) is not int or not 4 <= n <= 20 or len(anchors) != 4
                or any(type(v) is not int or not 0 <= v < n for v in anchors)
                or len(set(anchors)) != 4 or len(edges) > n*(n-1)//2):
            raise ValueError("invalid graph or anchors")
        tokens.extend((str(n), str(sum(1 << a for a in anchors)), str(len(edges))))
        for u, v in edges:
            if type(u) is not int or type(v) is not int or not 0 <= u < v < n:
                raise ValueError("invalid edge")
            tokens.extend((str(u), str(v)))
    return (" ".join(tokens)+"\n").encode("ascii")


class Pool:
    """One calling thread, one I/O thread and one persistent native process."""
    def __init__(self, exe, workers, monitor, directory):
        if type(workers) is not int or not 1 <= workers <= 64:
            raise ValueError("expected 1..64 workers")
        self.exe = str(Path(exe).resolve())
        self.workers = workers
        self.monitor = monitor
        self.log = Path(directory)/"math04.stderr.log"

    def __enter__(self):
        with self.log.open("ab") as log:
            self.proc = subprocess.Popen([self.exe, str(self.workers)],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=log)
        try:
            self.io = ThreadPoolExecutor(max_workers=1)
            if self.monitor is not None:
                self.monitor.native(self.proc.pid)
            return self
        except BaseException:
            self.proc.kill()
            self.proc.wait()
            self.proc.stdin.close()
            self.proc.stdout.close()
            raise

    def _exchange(self, wire):
        self.proc.stdin.write(wire)
        self.proc.stdin.flush()
        reply = self.proc.stdout.readline(1 << 20)
        if not reply.endswith(b"\n"):
            raise RuntimeError(f"math04 EOF or oversized reply. See {self.log.name}")
        return reply

    def run(self, cases):
        wire = _request(cases)
        try:
            reply = self.io.submit(self._exchange, wire).result(timeout=TIMEOUT)
            rows = json.loads(reply)
            if (not isinstance(rows, list) or len(rows) != len(cases)
                    or not all(isinstance(row, dict) for row in rows)):
                raise ValueError("math04 response shape mismatch")
            return rows
        except FutureTimeout as exc:
            self.proc.kill()
            raise TimeoutError(f"math04 exceeded {TIMEOUT}s") from exc
        except BaseException:
            self.proc.kill()
            raise

    def __exit__(self, kind, value, tb):
        try:
            if kind is not None:
                self.proc.kill()
            self.io.shutdown(wait=True)
            self.proc.stdin.close()
            code = self.proc.wait(timeout=5)
            if code and kind is None:
                raise RuntimeError(f"math04 exited {code}. See {self.log.name}")
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait()
            self.proc.stdin.close()
            self.proc.stdout.close()
            if self.monitor is not None:
                self.monitor.native(None)
