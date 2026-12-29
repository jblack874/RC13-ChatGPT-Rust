"""Persistent whole-graph proof client and matched, bounded worker calibration."""
from concurrent.futures import TimeoutError as FutureTimeout
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from cert04 import solve, verify
from protocol04 import Pool, TIMEOUT
from whole04 import sample

REPLY_LIMIT = 64 << 20
BUDGET = 20_000


def _request(cases, budget):
    if not 1 <= len(cases) <= 128:
        raise ValueError("expected 1..128 opt04 cases")
    if type(budget) is not int or not 0 <= budget < 1 << 64:
        raise ValueError("expected unsigned 64-bit expansion budget")
    tokens = [str(len(cases))]
    for case in cases:
        n, edges = case["n"], case["edges"]
        if type(n) is not int or not 0 <= n <= 20 or len(edges) > n*(n-1)//2:
            raise ValueError("invalid opt04 graph size")
        tokens.extend((str(n), str(budget), str(len(edges))))
        seen = set()
        for u, v in edges:
            if (type(u) is not int or type(v) is not int
                    or not 0 <= u < v < n or (u, v) in seen):
                raise ValueError("invalid or duplicate opt04 edge")
            seen.add((u, v))
            tokens.extend((str(u), str(v)))
    return (" ".join(tokens) + "\n").encode("ascii")


class OptPool(Pool):
    def __init__(self, exe, workers, monitor, directory):
        super().__init__(exe, workers, monitor, directory)
        self.log = Path(directory) / "opt04.stderr.log"

    def _exchange(self, wire):
        self.proc.stdin.write(wire)
        self.proc.stdin.flush()
        reply = self.proc.stdout.readline(REPLY_LIMIT + 1)
        if len(reply) > REPLY_LIMIT or not reply.endswith(b"\n"):
            raise RuntimeError(f"opt04 EOF or oversized reply. See {self.log.name}")
        return reply

    def run(self, cases, budget=BUDGET):
        wire = _request(cases, budget)
        try:
            reply = self.io.submit(self._exchange, wire).result(timeout=TIMEOUT)
            rows = json.loads(reply)
            if (not isinstance(rows, list) or len(rows) != len(cases)
                    or not all(isinstance(row, dict) for row in rows)):
                raise ValueError("opt04 response shape mismatch")
            return rows
        except FutureTimeout as exc:
            self.proc.kill()
            raise TimeoutError(f"opt04 exceeded {TIMEOUT}s") from exc
        except BaseException:
            self.proc.kill()
            raise


def _digest(value):
    wire = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    return sha256(wire).hexdigest()


def calibrate(exe, limit, monitor, d):
    """Replay each proof once. All later runs must match, ignoring worker IDs."""
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("expected worker limit 1..64")
    widths = sorted(w for w in {1, 2, 4, 6, 8, 10, limit} if w <= limit)
    cases = [sample(i) for i in range(96)]
    expected = [solve(case) for case in cases]
    comparisons = [dict(seed=i, optimum=value) for i, value in enumerate(expected)]
    results, reference, certified = {}, {}, {}
    for width in widths:
        results[width] = {}
        with OptPool(exe, width, monitor, d) as pool:
            for name, budget in (("expanded", BUDGET), ("zero", 0)):
                times = []
                jobs = [0] * width
                for run in range(6):
                    start = perf_counter()
                    rows = pool.run(cases, budget)
                    elapsed = (perf_counter() - start) * 1000
                    for row in rows:
                        worker = row.pop("worker", None)
                        if type(worker) is not int or not 0 <= worker < width:
                            raise ValueError("invalid opt04 worker")
                        if run:
                            jobs[worker] += 1
                    digest = _digest(rows)
                    if name not in reference:
                        reference[name] = digest
                        certified[name] = 0
                        for case, row, comparison in zip(cases, rows, comparisons):
                            status = verify(dict(case, expected=comparison["optimum"]), row)
                            if not 0 <= row["expanded"] <= budget:
                                raise ValueError("opt04 exceeded expansion budget")
                            certified[name] += int(status == "CERTIFIED")
                            comparison[name] = dict(status=status, lower=row["lower"],
                                                    upper=row["upper"], nodes=row["nodes"])
                        if budget and certified[name] != len(cases):
                            raise ValueError("expanded calibration left unresolved optima")
                    elif digest != reference[name]:
                        raise ValueError("worker count or repeated request changed opt04 proof")
                    if run:
                        times.append(round(elapsed, 5))
                    else:
                        first_ms = round(elapsed, 5)
                if not all(jobs):
                    raise ValueError("unused opt04 worker during calibration")
                results[width][name] = dict(first_ms=first_ms, median_ms=median(times),
                                            warm_ms=times, warm_jobs=jobs)
        ms = results[width]["expanded"]["median_ms"]
        print(f"  opt04 {width} workers, median {ms:.2f} ms / {len(cases)} graphs", flush=True)
    selected = min(widths, key=lambda w: results[w]["expanded"]["median_ms"])
    summary = dict(selected=selected, widths=widths, cases=len(cases), certified=certified,
                   median_ms=results[selected]["expanded"]["median_ms"])
    record = dict(**summary, input_sha256=_digest(cases), answers_sha256=reference,
                  measurement="Request encoding, IPC, Rust and JSON decoding. First batch "
                              "reported separately. Selection uses median of five warm batches.",
                  comparison="Same opt04 inputs at zero and 20000 expansions. Zero uses greedy "
                             "retention and disjoint packing. This is a budget comparison within DEV04.",
                  timings=results, queries=comparisons)
    (Path(d) / "opt04_calibration.json").write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return summary
