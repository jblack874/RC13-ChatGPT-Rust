"""Reproducible synthetic graphs for fixed four-anchor experiments.

A cone over a triangle-free graph realizes its edges as projected pairs.
An isolated base vertex adjacent to the apex becomes a forced deletion.
Three independent anchors, each adjacent to two parts of a tripartite
graph, can realize a triangle in the projection while avoiding a K4.
"""
import random
from itertools import combinations


def _case(n, edges, family, permutation=None):
    p = list(range(n)) if permutation is None else permutation
    pairs = sorted({tuple(sorted((p[a], p[b]))) for a, b in edges})
    return dict(n=n, edges=[list(e) for e in pairs],
                anchors=sorted(p[:4]), family=family)


def _cycle(start, size):
    return [(start+i, start+(i+1) % size) for i in range(size)]


def _cone(m, base, family, permutation=None):
    edges = [(0, i+4) for i in range(m)]
    edges.extend((a+4, b+4) for a, b in base)
    return _case(m+4, edges, family, permutation)


def controls():
    """Yield hand-solvable controls. None means anchors alone violate a constraint."""
    def known(case, minimum, matching):
        return dict(case, expected_min=minimum, expected_matching=matching)

    yield known(_case(4, [], 'anchors_only'), 0, 0)
    yield known(_case(7, [(4, 5), (4, 6), (5, 6)], 'outside_only'), 0, 0)
    yield known(_case(6, [(0, 1)], 'internal_edge'), None, 0)
    yield known(_case(6, [(0, 1), (0, 2), (1, 2)], 'internal_triangle'), None, 0)
    yield known(_case(7, [(0, 1), (0, 4), (1, 4)], 'two_anchors_force_one'), 1, 0)
    yield known(_cone(4, [(2, 0), (0, 1), (1, 3)], 'p4_greedy_trap'), 2, 2)
    yield known(_cone(7, [(0, v) for v in range(1, 7)], 'star6'), 1, 1)
    yield known(_cone(6, _cycle(0, 6), 'even_cycle6'), 3, 3)
    yield known(_cone(5, _cycle(0, 5), 'odd_cycle5'), 3, 2)
    yield known(_cone(10, _cycle(0, 5)+_cycle(5, 5), 'two_odd_cycles'), 6, 4)
    yield known(_cone(16, sum((_cycle(i, 5) for i in (0, 5, 10)), []),
                      'three_odd_cycles_and_forced'), 10, 6)
    # A second anchor forces the center of a three-leaf star. All pairs vanish.
    yield known(_case(8, [(0, x) for x in range(4, 8)] +
                      [(4, x) for x in range(5, 8)] + [(1, 4)],
                      'forced_center'), 1, 0)
    yield known(_case(7, [(4, 5), (4, 6), (5, 6), (0, 4), (0, 5),
                          (1, 5), (1, 6), (2, 6), (2, 4)],
                      'three_anchor_triangle'), 2, 1)


def sample(seed):
    """Generate one reproducible labeled instance. Seeds need not be nonisomorphic."""
    if type(seed) is not int or seed < 0:
        raise ValueError('seed must be a nonnegative integer')
    rng = random.Random(seed)
    m = rng.randrange(8, 17)
    permutation = list(range(m+4))
    rng.shuffle(permutation)
    branch = seed % 5
    if branch in (0, 1):
        # Begin with an odd cycle and attach the optional extra vertex as a leaf.
        size = m if m % 2 else m-1
        base = _cycle(0, size)
        if m > size:
            base.append((rng.randrange(size), size))
        neighbors = [set() for _ in range(m)]
        for x, y in base:
            neighbors[x].add(y)
            neighbors[y].add(x)
        candidates = list(combinations(range(m), 2))
        rng.shuffle(candidates)
        density = (0.10, 0.55)[branch]
        for x, y in candidates:
            if y in neighbors[x] or neighbors[x] & neighbors[y]:
                continue
            if rng.random() < density:
                neighbors[x].add(y)
                neighbors[y].add(x)
                base.append((x, y))
        return _cone(m, base, ('odd_sparse', 'odd_dense')[branch], permutation)

    if branch == 2:
        # Random bipartite graph with a matching saturating the smaller shore.
        a = rng.randrange(2, m//2+1)
        base = [(i % a, i+a) for i in range(m-a)]
        density = 0.08+0.6*rng.random()
        base += [(x, y) for x in range(a) for y in range(a, m)
                 if rng.random() < density]
        return _cone(m, base, 'bipartite', permutation)

    if branch == 3:
        # Each base vertex has a neighbor in both other parts. No singleton
        # projections. Each anchor sees only a bipartite neighborhood.
        groups = [list(range(4+i, m+4, 3)) for i in range(3)]
        edges = []
        for anchor in range(3):
            left, right = groups[anchor], groups[(anchor+1) % 3]
            rng.shuffle(left)
            rng.shuffle(right)
            edges.extend((anchor, v) for v in left+right)
            edges.extend((left[i % len(left)], right[i % len(right)])
                         for i in range(max(len(left), len(right))))
            density = 0.10+0.6*rng.random()
            edges.extend((x, y) for x in left for y in right if rng.random() < density)
        return _case(m+4, edges, 'three_anchor_tripartite', permutation)

    # Several independent odd-cycle components, a possible path and one
    # deliberately isolated base vertex to exercise forced deletion.
    base = _cycle(0, 5)
    cursor = 5
    while m-1-cursor >= 5:
        size = rng.choice([s for s in (5, 7, 9) if s <= m-1-cursor])
        base.extend(_cycle(cursor, size))
        cursor += size
    base.extend((v, v+1) for v in range(cursor, m-2))
    return _cone(m, base, 'odd_components_forced', permutation)
