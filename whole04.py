"""Unanchored K4-free graph controls and seeded synthetic workloads.

The optimum counts retained vertices. Each original maximal edge or triangle
must lose a vertex. Singleton cliques impose no condition. Constraints stay
fixed throughout a deletion search and are recomputed after an edge addition.
"""
import random
from itertools import combinations


def _graph(n, edges, family):
    pairs = sorted({tuple(sorted((u, v))) for u, v in edges})
    return dict(n=n, edges=[list(e) for e in pairs], family=family)


def _known(n, edges, family, expected, reason):
    return dict(_graph(n, edges, family), expected=expected, reason=reason)


def _path(n):
    return [(i, i + 1) for i in range(n - 1)]


def _cycle(n):
    return _path(n) + [(0, n - 1)]


def _multipartite(sizes):
    parts = [i for i, size in enumerate(sizes) for _ in range(size)]
    return [(u, v) for u, v in combinations(range(len(parts)), 2)
            if parts[u] != parts[v]]


def controls():
    """Yield graphs with analytical optima, including empty and order-20 cases."""
    for n in (0, 1, 6, 20):
        yield _known(n, [], f'edgeless_{n}', n, 'There are no forbidden cliques.')
    for n in (2, 5, 8, 19):
        yield _known(n, _path(n), f'path_{n}', (n + 1) // 2,
                     'Disjoint consecutive pairs bound retention. Even labels attain it.')
    for n in (4, 5, 10, 19):
        yield _known(n, _cycle(n), f'cycle_{n}', n // 2,
                     'Each retained vertex needs a distinct omitted successor. '
                     'Alternating vertices attain the bound.')
    yield _known(3, _cycle(3), 'triangle', 2,
                 'Only the triple is maximal. Any two vertices may remain.')
    for n in (7, 20):
        edges = [(i, i + 1) for i in range(0, n - 1, 2)]
        yield _known(n, edges, f'matching_{n}', n - len(edges),
                     'Retain one endpoint per pair and every isolated vertex.')
    for n in (6, 20):
        yield _known(n, _multipartite((1, n - 1)), f'star_{n}', n - 1,
                     'Omitting the center hits all maximal edges. At least one must be hit.')
    for sizes in ((2, 5), (5, 5), (9, 11), (2, 3, 4), (4, 4, 4), (6, 7, 7)):
        name = 'complete_' + '_'.join(map(str, sizes))
        yield _known(sum(sizes), _multipartite(sizes), name, sum(sizes) - min(sizes),
                     'Maximal cliques take one vertex per part. Emptying the smallest '
                     'part is optimal because at least one part must be empty.')
    yield _known(10, _cycle(3) + [(u + 3, v + 3) for u, v in _cycle(5)],
                 'triangle_cycle5_isolates', 6,
                 'The triangle contributes two, the five-cycle two and the isolates two.')
    yield _known(20, [(3*i + u, 3*i + v) for i in range(6) for u, v in _cycle(3)]
                 + [(18, 19)], 'six_triangles_one_edge', 13,
                 'Six separate triangles retain two each and the edge retains one.')
    yield _known(9, [(0, v) for v in range(1, 9)] + [(i, i + 1) for i in range(1, 9, 2)],
                 'windmill', 8,
                 'All four maximal triangles share the center. Removing it hits them all.')
    cells = range(9)
    rook = [(i, j) for i, j in combinations(cells, 2) if i // 3 == j // 3 or i % 3 == j % 3]
    yield _known(9, rook, 'rook_3x3', 6,
                 'Rows and columns are the maximal triangles. The three rows require '
                 'three deletions and the main diagonal hits all six triangles.')
    labels = list(combinations(range(5), 2))
    petersen = [(i, j) for i, j in combinations(range(10), 2)
                if set(labels[i]).isdisjoint(labels[j])]
    yield _known(10, petersen, 'petersen', 4,
                 'Three disjoint pairs cannot fit on five points. Retained pairs must '
                 'intersect pairwise, so they form a star of at most four or a triangle. '
                 'A four-edge star attains the bound.')


def examples():
    """Single-edge additions can change the optimum in either direction."""
    yield dict(
        before=_known(4, _cycle(4), 'square', 2,
                      'Disjoint opposite edges bound retention. Opposite vertices attain two.'),
        after=_known(4, _cycle(4) + [(0, 2)], 'diamond', 3,
                     'Both maximal triangles contain vertex 0. Omitting it suffices.'),
        reason='A diagonal puts all four formerly maximal edges into triangles. '
               'The new constraints permit three retained vertices.')
    yield dict(
        before=_known(5, _path(5), 'open_path_5', 3,
                      'Two disjoint edges require two deletions. Keep vertices 0, 2 and 4.'),
        after=_known(5, _cycle(5), 'closed_path_5', 2,
                     'Retained vertices need distinct omitted successors. Keep 0 and 2.'),
        reason='Closing the path adds a maximal edge and leaves every old edge maximal.')


def _greedy_graph(n, rng, density):
    # A new edge closes a K4 exactly when two adjacent common neighbors exist.
    adj = [set() for _ in range(n)]
    candidates = list(combinations(range(n), 2))
    rng.shuffle(candidates)
    edges = []
    for u, v in candidates:
        if rng.random() >= density:
            continue
        common = adj[u] & adj[v]
        if any(adj[w] & common for w in common):
            continue
        adj[u].add(v)
        adj[v].add(u)
        edges.append((u, v))
    return edges


def sample(seed):
    """Return one labeled K4-free graph. Distinct seeds may give isomorphic graphs."""
    if type(seed) is not int or seed < 0:
        raise ValueError('seed must be a nonnegative integer')
    rng = random.Random(seed)
    n = rng.randrange(10, 21)
    branch = seed % 6
    if branch == 0:
        # Two chordless cycles joined by a random perfect matching.
        n -= n % 2
        half = n // 2
        other = list(range(half, n))
        rng.shuffle(other)
        edges = _cycle(half) + [(u + half, v + half) for u, v in _cycle(half)]
        edges.extend(enumerate(other))
        family = 'cubic_two_cycles'
    elif branch == 1:
        # Each neighborhood in C_n squared induces a path on four vertices.
        edges = _cycle(n) + [(i, (i + 2) % n) for i in range(n)]
        family = 'regular_cycle_square'
    elif branch == 2:
        # Keep one triangle per complete block of three and random cross edges.
        edges = [(u, v) for u, v in combinations(range(n), 2)
                 if u % 3 != v % 3 and (u // 3 == v // 3 or rng.random() < 0.72)]
        family = 'triangle_rich_tripartite'
    elif branch == 3:
        # Disjoint blocks of three linked by bridges, optionally with a tail.
        edges = _path(n) + [(i, i + 2) for i in range(0, n - 2, 3)]
        family = 'sparse_triangle_chain'
    else:
        density = 0.19 if branch == 4 else 0.78
        edges = _greedy_graph(n, rng, density)
        family = 'sparse_greedy' if branch == 4 else 'dense_greedy'
    permutation = list(range(n))
    rng.shuffle(permutation)
    return _graph(n, ((permutation[u], permutation[v]) for u, v in edges), family)
