"""Check fixed-anchor certificates and summarize results by synthetic family."""

from cover04 import solve


def _bipartite(pairs):
    """Color all residual components, ignoring isolated vertices."""
    neighbors = {}
    for p in pairs:
        a = p & -p
        b = p ^ a
        neighbors.setdefault(a, []).append(b)
        neighbors.setdefault(b, []).append(a)
    colors = {}
    for start in neighbors:
        if start in colors:
            continue
        stack = [start]
        colors[start] = 0
        while stack:
            v = stack.pop()
            for w in neighbors[v]:
                if w not in colors:
                    colors[w] = 1 - colors[v]
                    stack.append(w)
                elif colors[w] == colors[v]:
                    return False
    return True


def _equal(label, value, expected):
    if (type(value) is not type(expected) or value != expected
            or (type(value) is list and any(type(x) is not int for x in value))):
        raise ValueError(f"{label} mismatch, got {value!r}, expected {expected!r}")


def check(case, native, ref=None):
    """Compare all mathematical fields. A worker may precompute the Python result."""
    if ref is None:
        ref = solve(case["n"], case["edges"], case["anchors"])
    if not isinstance(native, dict):
        raise ValueError("expected a native result object")
    for label in ("internal", "forced", "pairs", "profile", "witness"):
        if label not in native:
            raise ValueError(f"missing native {label}")
        _equal(label, native[label], ref[label])
    matching = len(ref["matching"])
    _equal("matching", native.get("matching"), matching)
    used = 0
    for edge in ref["matching"]:
        if edge not in ref["pairs"] or edge & used:
            raise ValueError("maximum matching certificate contains a bad edge")
        used |= edge
    occupied = greedy = 0
    for p in ref["pairs"]:
        if not p & occupied:
            occupied |= p
            greedy += 1
    _equal("greedy", native.get("greedy"), greedy)
    if not greedy <= matching <= 2 * greedy:
        raise ValueError("maximal matching bound violated")
    if "worker" in native and (type(native["worker"]) is not int or not 0 <= native["worker"] < 64):
        raise ValueError("invalid native worker")
    if "expected_min" in case:
        _equal("control minimum", ref["min_delete"], case["expected_min"])
    if "expected_matching" in case:
        _equal("control matching", matching, case["expected_matching"])
    profile = native["profile"]
    witness = native["witness"]
    outside = ((1 << case["n"]) - 1) ^ sum(1 << i for i in case["anchors"])
    if len(profile) != case["n"] - 3 or any(c < 0 for c in profile):
        raise ValueError("invalid retained-size profile")
    if native["internal"]:
        if (any(profile) or witness is not None or ref["min_delete"] is not None
                or ref["max_keep"] is not None or ref["optimal_count"] != 0):
            raise ValueError("internal constraint admits no feasible sets")
        return ref
    if (type(witness) is not int or witness & ~outside or witness & native["forced"]
            or any(witness & p == p for p in ref["pairs"])):
        raise ValueError("witness violates a projected constraint")
    keep = witness.bit_count()
    if profile[0] != 1 or not profile[keep] or any(profile[keep + 1:]):
        raise ValueError("witness cardinality does not maximize the profile")
    _equal("max_keep", keep, ref["max_keep"])
    _equal("min_delete", case["n"] - 4 - keep, ref["min_delete"])
    _equal("optimal_count", profile[keep], ref["optimal_count"])
    gap = ref["min_delete"] - ref["forced"].bit_count() - matching
    if gap < 0 or gap > matching:
        raise ValueError("residual cover violates matching bounds")
    if gap and _bipartite(ref["pairs"]):
        raise ValueError("bipartite residual cover must equal maximum matching")
    return ref


def update(stats, seed, case, native, ref):
    """Count feasible optima and keep one replayable example of each maximum."""
    family = case["family"]
    if family not in stats:
        stats[family] = dict(cases=0, internal=0, gap_hist={}, greedy_loss_hist={},
                             optimal_count_hist={}, best_gap=None,
                             best_greedy_loss=None, best_optimal_count=None)
    row = stats[family]
    row["cases"] += 1
    row["internal"] += int(ref["internal"])
    metrics = {"greedy_loss": native["matching"] - native["greedy"]}
    if not ref["internal"]:
        metrics["gap"] = ref["min_delete"] - ref["forced"].bit_count() - native["matching"]
        metrics["optimal_count"] = ref["optimal_count"]
    for name, value in metrics.items():
        hist = row[name + "_hist"]
        key = str(value)
        hist[key] = hist.get(key, 0) + 1
        best = "best_" + name
        if row[best] is None or value > row[best]["value"]:
            row[best] = dict(value=value, seed=seed, case=case,
                             certificate=dict(ref, greedy=native["greedy"]))
