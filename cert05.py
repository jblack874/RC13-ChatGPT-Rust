"""Independent replay of DEV05's root packing leaf and unchanged DEV04.1 DAGs."""

import cert04


def _bounds(full, forbidden):
    # Count each intersecting original constraint once, including the mask
    # itself. Scores are frozen before packing, even when masks are skipped.
    def priority(mask):
        score = sum(bool(mask & other) for other in forbidden)
        return score, mask.bit_count(), mask

    old = cert04._packing_bound(full, forbidden)
    alternate = cert04._packing_bound(full, sorted(forbidden, key=priority))
    return old, min(old, alternate)


def bounds(case):
    """Return baseline and best-of-two upper bounds for the full graph."""
    forbidden = cert04._constraints(case)
    return _bounds((1 << case["n"]) - 1, forbidden)


def _greedy(n, forbidden):
    state = (1 << n) - 1
    while state:
        degree = [0] * n
        best = 0
        # The first vertex to reach the maximum wins a tie. The original
        # edge-then-triangle order is independent of the alternate packing.
        for mask in forbidden:
            if mask & state != mask:
                continue
            while mask:
                v = (mask & -mask).bit_length() - 1
                degree[v] += 1
                if degree[v] > degree[best]:
                    best = v
                mask &= mask - 1
        if degree[best] == 0:
            break
        state ^= 1 << best
    return state


def greedy(case):
    """Reconstruct the native root witness as a retained-vertex mask."""
    forbidden = cert04._constraints(case)
    return _greedy(case["n"], forbidden)


def _verify_root(case, answer):
    forbidden = cert04._constraints(case)
    n = case["n"]
    full = (1 << n) - 1
    row = answer["proof"][0]
    if any(type(x) is not int for x in row) or row != [full, -2]:
        raise ValueError("alternate packing requires a single full root")
    if any(type(answer.get(k)) is not int for k in
           ("nodes", "expanded", "lower", "upper", "witness")):
        raise ValueError("expected integer counts, bounds and witness")
    if answer["nodes"] != 1 or answer["expanded"] != 0:
        raise ValueError("alternate packing is an unexpanded root leaf")
    if "worker" in answer and (type(answer["worker"]) is not int or not 0 <= answer["worker"] < 64):
        raise ValueError("invalid worker")
    old, upper = _bounds(full, forbidden)
    if upper >= old or answer["upper"] != upper:
        raise ValueError("alternate packing must strictly tighten the original bound")
    witness = answer["witness"]
    lower = answer["lower"]
    if (witness != _greedy(n, forbidden) or lower != witness.bit_count()
            or lower > upper or any(witness & mask == mask for mask in forbidden)):
        raise ValueError("invalid greedy witness or lower bound")
    expected = case.get("expected")
    if expected is not None and (type(expected) is not int or not lower <= expected <= upper):
        raise ValueError("claimed bounds exclude the known optimum")
    return "CERTIFIED" if lower == upper else "HOLD_BUDGET"


def verify(case, answer):
    """Accept -2 only at a solitary root. All other DAGs use the old rules."""
    proof = answer.get("proof") if isinstance(answer, dict) else None
    if (isinstance(proof, list) and len(proof) == 1 and isinstance(proof[0], list)
            and len(proof[0]) == 2 and proof[0][1] == -2):
        status = _verify_root(case, answer)
    else:
        status = cert04.verify(case, answer)
    if "status" in answer and answer["status"] != status:
        raise ValueError("reported status differs from the certified interval")
    return status
