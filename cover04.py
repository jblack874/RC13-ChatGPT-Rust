"""Exact fixed-anchor profiles for K4-free graphs of order 4 through 20.

All masks retain the original vertex labels. An edge is maximal only if
its endpoints have no common neighbor. Every triangle is maximal here.
Only maximal edges/triangles touching an anchor impose constraints.
"""

from math import comb


def _indices(mask):
    while mask:
        b = mask & -mask
        yield b.bit_length() - 1
        mask ^= b


def _graph(n, edges, anchors):
    if type(n) is not int or not 4 <= n <= 20:
        raise ValueError("order must be 4 through 20")
    adj = [0] * n

    def valid(v):
        return type(v) is int and 0 <= v < n

    try:
        a = tuple(anchors)
        if len(a) != 4 or not all(map(valid, a)) or len(set(a)) != 4:
            raise ValueError("four distinct anchor labels required")
        for u, v in edges:
            if not valid(u) or not valid(v) or u == v or adj[u] & (1 << v):
                raise ValueError("invalid or repeated undirected edge")
            adj[u] |= 1 << v
            adj[v] |= 1 << u
    except TypeError as exc:
        raise ValueError("expected anchor labels and edge pairs") from exc
    return adj, sum(1 << v for v in a)


def _constraints(adj, anchors):
    """Enumerate each clique once, including K4 checks away from anchors."""
    projected = set()
    for u, neighbors in enumerate(adj):
        for v in _indices(neighbors & (-2 << u)):
            edge = (1 << u) | (1 << v)
            common = neighbors & adj[v]
            if not common and edge & anchors:
                projected.add(edge & ~anchors)
            for w in _indices(common & (-2 << v)):
                if common & adj[w]:
                    raise ValueError("K4 outside fixed-anchor scope")
                triangle = edge | (1 << w)
                if triangle & anchors:
                    projected.add(triangle & ~anchors)
    forced = sum(p for p in projected if p.bit_count() == 1)
    pairs = sorted(p for p in projected if p.bit_count() == 2 and not (p & forced))
    return 0 in projected, forced, pairs


def _matching(mask, adj, cache):
    """Maximum matching by leaving the pivot unmatched or taking one incident edge."""
    if mask in cache:
        return cache[mask]
    u = min(_indices(mask), key=lambda i: (adj[i] & mask).bit_count())
    bit = 1 << u
    rest = mask ^ bit
    best = ()
    upper = mask.bit_count() // 2
    for v in _indices(adj[u] & rest):
        b = 1 << v
        candidate = (bit | b,) + _matching(rest ^ b, adj, cache)
        if len(candidate) > len(best):
            best = candidate
        if len(best) == upper:
            break
    if len(best) < upper:
        other = _matching(rest, adj, cache)
        if len(other) > len(best):
            best = other
    cache[mask] = best
    return best


# P_G(x) = P_(G-u)(x) + x P_(G-N[u])(x). Evaluate in base 2**17 so
# every coefficient fits in one digit: at most 2**16 subsets in total.
_BITS = 17


def _independent(mask, adj, cache):
    """Return the packed independence polynomial and the least maximum mask."""
    if mask in cache:
        return cache[mask]
    u = max(_indices(mask), key=lambda i: (adj[i] & mask).bit_count())
    if not (adj[u] & mask):
        count = mask.bit_count()
        poly = sum(comb(count, k) << (_BITS * k) for k in range(count + 1))
        answer = poly, mask
    else:
        b = 1 << u
        rest = mask ^ b
        p0, w0 = _independent(rest, adj, cache)
        p1, w1 = _independent(rest & ~adj[u], adj, cache)
        w1 |= b
        best = max((w0, w1), key=lambda w: (w.bit_count(), -w))
        answer = p0 + (p1 << _BITS), best
    cache[mask] = answer
    return answer


def solve(n, edges, anchors):
    """Compute all feasible outside-set counts and an optimum certificate.

    An internal violation precludes every retained set, even the empty one.
    A singleton constraint forces deletion. After removing forced vertices,
    feasible sets are precisely independent sets of the residual pair graph.
    Their complements give the minimum deletion size and all optimal counts.
    Maximum matching is computed independently as a lower bound on the
    residual cover size. Matching size need not equal minimum cover size.
    """
    graph, a = _graph(n, edges, anchors)
    internal, forced, pairs = _constraints(graph, a)
    free = ((1 << n) - 1) & ~(a | forced)
    adj = [0] * n
    active = 0
    for edge in pairs:
        u, v = _indices(edge)
        adj[u] |= 1 << v
        adj[v] |= 1 << u
        active |= edge
    matching = sorted(_matching(active, adj, {0: ()}))
    size = n - 4
    if internal:
        witness = keep = delete = None
        optimal = 0
        profile = [0] * (size + 1)
    else:
        packed, witness = _independent(free, adj, {0: (1, 0)})
        profile = [(packed >> (_BITS * k)) & ((1 << _BITS) - 1) for k in range(size + 1)]
        keep = witness.bit_count()
        delete = size - keep
        optimal = profile[keep]
    return dict(internal=internal, forced=forced, pairs=pairs, matching=matching,
                min_delete=delete, max_keep=keep, witness=witness,
                optimal_count=optimal, profile=profile)
