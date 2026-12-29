"""Fixed independent whole-graph checks for the native optimizer."""

import json
from itertools import combinations

from cert04 import solve, verify
from whole04 import controls, examples


# Counts by maximum feasible size k=0..n from direct clique and subset enumeration.
_HIST = (
    (1,), (0, 1), (0, 1, 1), (0, 0, 7, 1), (0, 0, 18, 44, 1),
    (0, 0, 12, 590, 355, 1), (0, 0, 0, 4252, 19465, 3908, 1),
)


def _save(d, name, data):
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _run(pool, cases, budget=20000):
    if not 1 <= len(cases) <= 64:
        raise ValueError("fixed gate batch must have 1 through 64 cases")
    results = pool.run(cases, budget=budget)
    if not isinstance(results, list) or len(results) != len(cases):
        raise ValueError("missing or extra native replies")
    return results


def _certify(case, answer, expected):
    if verify(case, answer) != "CERTIFIED":
        raise ValueError(f"fixed gate requires a closed interval for {case}")
    if solve(case) != expected or answer["lower"] != expected:
        raise ValueError(f"independent optimum mismatch for {case}")
    return dict(case=case, answer=answer, optimum=expected)


def controls_gate(pool, d):
    """Check closed forms, opposite edge-addition effects, and a deliberate hold."""
    fixed = list(controls())
    pairs = list(examples())
    if len(fixed) != 28 or len({c["family"] for c in fixed}) != 28 or len(pairs) != 2:
        raise ValueError("incomplete whole-graph control catalog")
    cases = fixed + [p[k] for p in pairs for k in ("before", "after")]
    records = [_certify(c, a, c["expected"]) for c, a in zip(cases, _run(pool, cases))]
    changes = []
    for i, pair in enumerate(pairs):
        pos = len(fixed) + 2 * i
        before, after = records[pos:pos + 2]
        left = set(map(tuple, before["case"]["edges"]))
        right = set(map(tuple, after["case"]["edges"]))
        if (before["case"]["n"] != after["case"]["n"]
                or left - right or len(right - left) != 1):
            raise ValueError("edge example must add exactly one edge")
        delta = after["optimum"] - before["optimum"]
        changes.append(dict(before=before, after=after, added_edge=list(next(iter(right - left))),
                            delta=delta, reason=pair["reason"]))
    deltas = [c["delta"] for c in changes]
    if sorted(deltas) != [-1, 1]:
        raise ValueError("expected both a gain and a loss after single-edge additions")

    cycle = next(c for c in fixed if c["family"] == "cycle_5")
    held = _run(pool, [cycle], budget=0)[0]
    status = verify(cycle, held)
    if (status != "HOLD_BUDGET" or held.get("expanded", 0) != 0
            or held["proof"] != [[31, 0]] or (held["lower"], held["upper"]) != (2, 3)):
        raise ValueError("zero-budget five-cycle must retain the interval [2, 3]")
    rejected = {}
    for name, corrupt in (("adjacent_witness", dict(held, witness=3)),
                          ("invalid_branch", dict(held, proof=[[31, 1]]))):
        try:
            verify(cycle, corrupt)
        except ValueError as exc:
            rejected[name] = str(exc)
        else:
            raise ValueError(f"accepted tampered certificate {name}")
    summary = dict(controls=len(fixed), edge_examples=len(changes), deltas=deltas,
                   certified=len(records), zero_budget=status, tamper_rejections=len(rejected))
    _save(d, "whole_controls.json", dict(summary=summary, controls=records[:len(fixed)],
          edge_additions=changes, zero_budget=dict(case=cycle, answer=held, status=status),
          rejected_mutations=rejected))
    return summary


def _labeled(n):
    """Generate by edge code. Check clique maximality on the original vertex sets."""
    vertices = range(n)
    pairs = list(combinations(vertices, 2))
    subsets = [frozenset(s) for k in range(n, -1, -1) for s in combinations(vertices, k)]
    clique_tests = [(frozenset(t), tuple(combinations(t, 2)))
                    for k in (4, 3) for t in combinations(vertices, k)]
    for code in range(1 << len(pairs)):
        edges = {e for i, e in enumerate(pairs) if code & (1 << i)}
        triangles = []
        for clique, required in clique_tests:
            if edges.issuperset(required):
                if len(clique) == 4:
                    break
                triangles.append(clique)
        else:
            maximal = triangles + [p for p in map(frozenset, edges)
                                   if not any(p < t for t in triangles)]
            # First feasible literal subset in descending size order is optimal.
            optimum = next(len(s) for s in subsets if not any(e <= s for e in maximal))
            case = dict(n=n, edges=[list(e) for e in sorted(edges)], family="labeled")
            yield code, case, optimum


def census_gate(pool, d):
    """Certify every K4-free labeled graph of order 0 through 6."""
    orders = []
    checked = total = 0
    for n, expected in enumerate(_HIST):
        hist = [0] * (n + 1)
        possible = 1 << (n * (n - 1) // 2)
        total += possible
        samples = {}
        batch = []

        def flush():
            nonlocal checked
            answers = _run(pool, [entry[1] for entry in batch])
            for (code, case, optimum), answer in zip(batch, answers):
                record = _certify(case, answer, optimum)
                record["edge_code"] = code
                hist[optimum] += 1
                checked += 1
                if ("smallest_optimum" not in samples
                        or optimum < samples["smallest_optimum"]["optimum"]):
                    samples["smallest_optimum"] = record
                if ("most_nodes" not in samples
                        or answer["nodes"] > samples["most_nodes"]["answer"]["nodes"]):
                    samples["most_nodes"] = record
                if checked % 4096 == 0:
                    print(f"Whole-graph census | order {n} | {checked:,} / 28,659 certified",
                          flush=True)
            batch.clear()

        for entry in _labeled(n):
            batch.append(entry)
            if len(batch) == 64:
                flush()
        if batch:
            flush()
        if tuple(hist) != expected:
            raise ValueError(f"order {n} count discrepancy, got {hist}, expected {expected}")
        orders.append(dict(n=n, labeled=possible, excluded_k4=possible - sum(hist),
                           certified=sum(hist), optimum_counts_by_k=hist, samples=samples))
        print(f"Whole-graph census | order {n} complete | {sum(hist):,} certified", flush=True)
    if (total, checked) != (33868, 28659):
        raise ValueError("incomplete whole-graph census")
    summary = dict(orders=[row["n"] for row in orders], labeled=total, certified=checked,
                   excluded_k4=total - checked, by_order=[row["certified"] for row in orders])
    _save(d, "whole_census.json", dict(summary=summary, orders=orders,
          convention="Edge code bit i denotes the ith lexicographic vertex pair, starting at zero. "
                     "Optimum count index k denotes k retained vertices. Labels are distinct."))
    return summary
