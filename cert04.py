"""Certificates for the largest set avoiding all original maximal edges and triangles.

Graph labels are zero-based. The constraints are fixed once on the whole graph.
Neither checking a proof nor computing the independent optimum invokes Rust.
"""

from functools import lru_cache


def _constraints(case):
    if not isinstance(case, dict) or type(case.get("n")) is not int or not 0 <= case["n"] <= 20:
        raise ValueError("expected a graph of order 0 through 20")
    n = case["n"]
    edges = case.get("edges")
    if not isinstance(edges, (list, tuple)):
        raise ValueError("expected a list of edges")
    adj = [set() for _ in range(n)]
    for pair in edges:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("expected two endpoints")
        u, v = pair
        if (type(u) is not int or type(v) is not int or not 0 <= u < v < n
                or v in adj[u]):
            raise ValueError("invalid or repeated edge")
        adj[u].add(v)
        adj[v].add(u)
    maximal_edges = []
    triangles = []
    for u, v in edges:
        common = adj[u] & adj[v]
        if not common:
            maximal_edges.append((1 << u) | (1 << v))
        for w in common:
            if w > v:
                if not common.isdisjoint(adj[w]):
                    raise ValueError("K4 outside whole-graph scope")
                triangles.append((1 << u) | (1 << v) | (1 << w))
    return sorted(maximal_edges) + sorted(triangles)


def _components(s, forbidden):
    """Merge intersecting active constraints and count leftover vertices."""
    groups = []
    isolated = s
    for e in forbidden:
        if e & s != e:
            continue
        isolated &= ~e
        remaining = []
        for group in groups:
            if e & group:
                e |= group
            else:
                remaining.append(group)
        remaining.append(e)
        groups = remaining
    return groups, isolated.bit_count()


def _packing_bound(s, forbidden):
    available = s
    bound = s.bit_count()
    for e in forbidden:
        if available & e == e:
            available ^= e
            bound -= 1
    return bound


def verify(case, answer):
    """Replay a postorder proof DAG. Reject any structural or numerical mismatch.

    A witness is a lower bound. Disjoint original constraints each require
    one omission. A contained constraint permits branching over its omissions.
    Disconnected components have additive optima. A genuine interval remains
    HOLD_BUDGET even if a separate computation knows the exact answer.
    """
    forbidden = _constraints(case)
    n = case["n"]
    full = (1 << n) - 1
    if (not isinstance(answer, dict)
            or any(type(answer.get(k)) is not int for k in ("nodes", "lower", "upper", "witness"))):
        raise ValueError("expected integer node count, bounds and witness")
    lower, upper, witness = answer["lower"], answer["upper"], answer["witness"]
    if not 0 <= lower <= upper <= n:
        raise ValueError("inconsistent claimed bounds")
    if not 0 <= witness <= full or witness.bit_count() != lower:
        raise ValueError("witness outside graph or wrong size")
    if any(witness & e == e for e in forbidden):
        raise ValueError("witness contains a forbidden clique")
    expected = case.get("expected")
    if expected is not None and (type(expected) is not int or not lower <= expected <= upper):
        raise ValueError("claimed bounds exclude the known optimum")
    proof = answer.get("proof")
    if not isinstance(proof, list) or not 1 <= len(proof) <= min(full + 1, answer["nodes"]):
        raise ValueError("invalid proof length or node count")
    if "worker" in answer and (type(answer["worker"]) is not int or not 0 <= answer["worker"] < 64):
        raise ValueError("invalid worker")

    bounds = {}
    referenced = set()
    constraints = set(forbidden)
    expanded = 0
    for row in proof:
        if not isinstance(row, list) or len(row) != 2 or any(type(x) is not int for x in row):
            raise ValueError("expected proof record [state, rule]")
        s, rule = row
        if not 0 <= s <= full or s in bounds:
            raise ValueError("duplicate or invalid proof state")
        if rule == 0:
            bounds[s] = _packing_bound(s, forbidden)
            continue
        expanded += 1
        if rule == -1:
            children, extra = _components(s, forbidden)
            if not children or s in children:
                raise ValueError("component split did not reduce the state")
        else:
            if rule not in constraints or rule & s != rule:
                raise ValueError("branch must name a contained original constraint")
            children = []
            remaining = rule
            while remaining:
                b = remaining & -remaining
                children.append(s ^ b)
                remaining ^= b
        if any(child not in bounds for child in children):
            raise ValueError("proof child absent or out of postorder")
        referenced.update(children)
        if rule == -1:
            bounds[s] = extra + sum(bounds[c] for c in children)
        else:
            bounds[s] = max(bounds[c] for c in children)

    # In postorder every unreferenced record is a root. There must be just one.
    if full not in bounds or bounds.keys() - referenced != {full}:
        raise ValueError("proof missing its full root or contains unreachable states")
    if bounds[full] != upper:
        raise ValueError("upper bound differs from proof")
    if "expanded" in answer and (type(answer["expanded"]) is not int or answer["expanded"] != expanded):
        raise ValueError("expansion count differs from proof")
    return "CERTIFIED" if lower == upper else "HOLD_BUDGET"


@lru_cache(maxsize=11)
def _right_subsets(width):
    """Bit positions represent right subsets in order of increasing size."""
    count = 1 << width
    order = sorted(range(count), key=int.bit_count)
    supersets = [0] * count
    for i, s in enumerate(order):
        supersets[s] = 1 << i
    for j in range(width):
        step = 1 << j
        for start in range(0, count, 2 * step):
            for s in range(start, start + step):
                supersets[s] |= supersets[s + step]
    return tuple(supersets), tuple(s.bit_count() for s in order)


def solve(case):
    """Independent optimum via two half-universes and Boolean subset transforms.

    For each chosen left subset, collect all forbidden right completions as
    one bit vector. Its highest unset bit gives the largest compatible right
    subset. The halves have at most 1024 subsets each, even at order 20.
    """
    forbidden = _constraints(case)
    n = case["n"]
    width = n // 2
    left_count = 1 << (n - width)
    supersets, cardinality = _right_subsets(width)
    bad = [0] * left_count
    for edge in forbidden:
        bad[edge >> width] |= supersets[edge & ((1 << width) - 1)]
    # Accumulate constraints whose left part is contained in each left subset.
    for i in range(n - width):
        step = 1 << i
        for start in range(0, left_count, 2 * step):
            for left in range(start, start + step):
                bad[left + step] |= bad[left]
    best = 0
    for left, rejected in enumerate(bad):
        allowed = supersets[0] ^ rejected
        if allowed:
            best = max(best, left.bit_count() + cardinality[allowed.bit_length() - 1])
    return best
