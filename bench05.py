"""Matched DEV04.1 and DEV05 release benchmarks. Run after the locked Rust build."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

import cert04
import cert05
from optpool04 import OptPool, _digest, _request
from whole04 import sample


ROOT = Path(__file__).resolve().parent
COUNT, BATCH, ROUNDS = 6000, 24, 6
BUDGETS = (0, 20_000)
ARMS = {"A": "opt04", "B": "opt05"}
# Canonical compact JSON, sorted object keys, ascending seed order. The second
# commitment is from the separate Python replay of the DEV04.1 traversal.
GRAPH_SHA = "539cc47a6cd32c73d7f98c2c40c38e18f165ebe9e3c3a78b9a30bb51155d8147"
ROWS_SHA = "ed3e9849596bccf73270406ab1feed948275bc72225174ca3770547bbb1a8161"
COLUMNS = ["seed", "greedy_size", "upper_A", "upper_B", "optimum",
           "full_nodes_A", "full_expanded_A", "full_nodes_B", "full_expanded_B"]
TOTALS = ("proof_nodes", "expanded", "certified", "sum_lower", "sum_upper")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def tool(*args):
    try:
        return subprocess.check_output(args, cwd=ROOT, stderr=subprocess.DEVNULL,
                                       timeout=10, text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def metadata(exes):
    files = ["Cargo.toml", "Cargo.lock", "src/lib.rs", "src/bin/opt04.rs",
             "src/bin/opt05.rs", "bench05.py", "cert04.py", "cert05.py",
             "whole04.py", "optpool04.py", "protocol04.py"]
    return dict(utc=datetime.now(timezone.utc).isoformat(), system=platform.system(),
                release=platform.release(), architecture=platform.machine(),
                logical_cpus=os.cpu_count(), python=platform.python_version(),
                rustc=tool("rustc", "-vV"), cargo=tool("cargo", "--version"),
                git_head=tool("git", "rev-parse", "--verify", "HEAD"),
                source_sha256={f: sha256((ROOT / f).read_bytes()).hexdigest() for f in files},
                binary_sha256={arm: sha256(path.read_bytes()).hexdigest()
                               for arm, path in exes.items()})


def validate(seed, case, replies, totals):
    """Independently check both budgets and record one comparison row per seed."""
    optimum = cert04.solve(case)
    known = dict(case, expected=optimum)
    old, new = cert05.bounds(case)
    witness = cert05.greedy(case)
    lower, full = witness.bit_count(), (1 << case["n"]) - 1
    require(lower <= optimum <= new <= old, f"seed {seed}: oracle bounds")
    row = [seed, lower, old, new, optimum]
    for budget in BUDGETS:
        for arm, check in (("A", cert04.verify), ("B", cert05.verify)):
            answer = replies[budget][arm]
            tag = f"seed {seed} budget {budget} arm {arm}"
            try:
                status = check(known, answer)
            except ValueError as exc:
                raise ValueError(f"{tag}: {exc}") from exc
            require(answer.get("worker") == 0 and answer["nodes"] == len(answer["proof"])
                    and 0 <= answer["expanded"] <= budget, f"{tag}: counts or worker")
            upper = old if arm == "A" else new
            if budget == 0 or lower == upper:
                rule = -2 if upper < old else 0
                require(answer["proof"] == [[full, rule]] and answer["expanded"] == 0
                        and answer["witness"] == witness and answer["lower"] == lower
                        and answer["upper"] == upper, f"{tag}: root policy")
            elif arm == "B":
                require(answer == replies[budget]["A"], f"{tag}: fallback changed")
            if budget:
                require(status == "CERTIFIED", f"{tag}: unresolved at full budget")
                row.extend([answer["nodes"], answer["expanded"]])
            totals[budget][arm].update(proof_nodes=answer["nodes"], expanded=answer["expanded"],
                                       certified=int(status == "CERTIFIED"),
                                       sum_lower=answer["lower"], sum_upper=answer["upper"])
    return row


def warmup(pools, batches):
    totals = {b: {a: Counter() for a in ARMS} for b in BUDGETS}
    digests = {b: {a: [] for a in ARMS} for b in BUDGETS}
    rows = []
    for batch in batches:
        results = {b: {a: pools[a].run(batch, b) for a in ARMS} for b in BUDGETS}
        for budget in BUDGETS:
            for arm in ARMS:
                digests[budget][arm].append(_digest(results[budget][arm]))
        for i, case in enumerate(batch):
            replies = {b: {a: results[b][a][i] for a in ARMS} for b in BUDGETS}
            rows.append(validate(len(rows), case, replies, totals))
        if len(rows) % 1200 == 0:
            print(f"Checked {len(rows)}/{COUNT} seeds at both budgets", flush=True)
    require(len(rows) == COUNT and _digest(rows) == ROWS_SHA, "nine-field replay digest mismatch")
    return rows, totals, digests


def timed_pools(pools, batches, digests, budget):
    rounds = []
    for r in range(1, ROUNDS + 1):
        order = "AB" if r % 2 else "BA"
        for arm in order:
            samples = []
            for i, batch in enumerate(batches):
                start = perf_counter_ns()
                rows = pools[arm].run(batch, budget)
                samples.append(perf_counter_ns() - start)
                require(_digest(rows) == digests[budget][arm][i],
                        f"changed proof at {budget=} round {r} arm {arm} batch {i}")
                del rows
            rounds.append(dict(round=r, arm=arm, ns=sum(samples), batch_ns=samples))
        print(f"Pool budget {budget}, round {r}/{ROUNDS} {order} verified", flush=True)
    return rounds


def timed_native(exe, batches, budget, totals):
    """Read the paired in-process timer. Check even its untimed warm-up counters."""
    wire = b"".join(_request(batch, budget) for batch in batches)
    out = subprocess.run([str(exe), "--paired"], input=wire, stdout=subprocess.PIPE,
                         check=True, timeout=600).stdout.decode("ascii").splitlines()
    require(len(out) == 2 * (ROUNDS + 1), "unexpected paired timing row count")
    rounds = []
    for i, line in enumerate(out):
        fields = line.split()
        r = i // 2
        require(len(fields) == 8 and int(fields[0]) == r and fields[1] in ARMS,
                f"malformed paired timing row {i}")
        arm, ns = fields[1], int(fields[2])
        counters = dict(zip(TOTALS, map(int, fields[3:])))
        require(ns > 0 and counters == dict(totals[arm]),
                f"native counters or timer differ at {budget=} round {r} arm {arm}")
        order = "AB" if r % 2 else "BA"
        require(arm == order[i % 2], f"paired round {r} must use {order} order")
        rounds.append(dict(round=r, arm=arm, ns=ns, **counters))
    print(f"Paired native budget {budget}, warm-up and {ROUNDS} rounds verified", flush=True)
    return rounds


def summarize(rounds):
    times = {a: [r["ns"] for r in rounds if r["arm"] == a and r["round"]] for a in ARMS}
    require(all(len(values) == ROUNDS for values in times.values()), "incomplete rounds")
    a, b = map(median, (times["A"], times["B"]))
    return dict(A_ms=round(a / 1e6, 4), B_ms=round(b / 1e6, 4), ratio_A_over_B=round(a / b, 5))


def main():
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="DEV05_", dir=evidence))
    print("DEV05 evidence", directory.relative_to(ROOT), flush=True)
    ext = ".exe" if os.name == "nt" else ""
    exes = {a: ROOT / "target" / "release" / (name + ext) for a, name in ARMS.items()}
    info = metadata(exes)
    cases = [sample(seed) for seed in range(COUNT)]
    require(_digest(cases) == GRAPH_SHA, "graph digest differs from pinned corpus")
    print(f"Verified {COUNT} graphs, SHA-256 {GRAPH_SHA}", flush=True)
    batches = [cases[i:i+BATCH] for i in range(0, COUNT, BATCH)]
    (directory / "A").mkdir()
    (directory / "B").mkdir()
    with (OptPool(exes["A"], 1, None, directory / "A") as a,
          OptPool(exes["B"], 1, None, directory / "B") as b):
        pools = {"A": a, "B": b}
        rows, totals, digests = warmup(pools, batches)
        (directory / "cases05.json").write_text(json.dumps(rows, separators=(",", ":")),
                                                encoding="ascii")
        counts = dict(graphs=COUNT, improved=sum(x[3] < x[2] for x in rows),
                      new_closed=sum(x[1] == x[3] < x[2] for x in rows), totals=totals)
        print("DEV05_COUNTS", json.dumps(counts, separators=(",", ":")), flush=True)
        pool = {b: timed_pools(pools, batches, digests, b) for b in BUDGETS}
    native = {b: timed_native(exes["B"], batches, b, totals[b]) for b in BUDGETS}
    raw = dict(pool=pool, native=native)
    times = {name: {b: summarize(data[b]) for b in BUDGETS} for name, data in raw.items()}
    report = dict(status="PASS", metadata=info, arms=ARMS, width=1, batch_size=BATCH,
                  rounds=ROUNDS, graph_sha256=GRAPH_SHA, rows_sha256=ROWS_SHA, columns=COLUMNS,
                  counts=counts, proof_batch_sha256=digests, raw=raw, median=times,
                  scope=dict(pool="Sum of request encoding, IPC, Rust and JSON decoding per batch. "
                                  "One validation pass warms each pool. Hash checks excluded.",
                             native="opt05 --paired times graph analysis, search, proof creation, "
                                    "aggregate counters and deallocation. Excludes parsing, "
                                    "output and round 0. "
                                    "Per-arm totals compared with the separate executable runs.",
                             ratio="Median A divided by median B across six warm passes."))
    (directory / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("DEV05_TIMES", json.dumps(times, separators=(",", ":")), flush=True)
    print("DEV05 BENCHMARK COMPLETE", (directory / "report.json").relative_to(ROOT), flush=True)


if __name__ == "__main__":
    main()
