"""Exhaustive labelled checks for two finite catalogues.

Each graph is counted once per catalogue, with anchors 0,1,2,3. The
catalogues overlap. Counts are not counts of isomorphism classes.
This module has no dependence on either implementation under test.
"""
from collections import Counter
from itertools import combinations


def _graphs(vertices, forbidden_order):
    """Filter by testing the edge set of each forbidden complete subgraph."""
    vertices = list(vertices)
    edges = list(combinations(vertices, 2))
    bit = {e: 1 << i for i, e in enumerate(edges)}
    forbidden = [sum(bit[e] for e in combinations(c, 2))
                 for c in combinations(vertices, forbidden_order)]
    for flags in range(1 << len(edges)):
        if not any(flags & f == f for f in forbidden):
            yield [e for e in edges if flags & bit[e]]


def _batches(items):
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) == 256:
            yield batch
            batch = []
    if batch:
        yield batch


def _mask(vertices):
    return sum(1 << v for v in vertices)


def _matching_size(edges, outside):
    """Try literal subsets of edges; the largest possible subset has size three."""
    for size in range(min(len(edges), outside // 2), 0, -1):
        for group in combinations(edges, size):
            if len(set().union(*group)) == size * 2:
                return size
    return 0


def _literal(n, edges):
    """Test maximality by trying every one-vertex extension in the full graph."""
    vertices = set(range(n))
    graph = set(edges)
    maximal = []
    for size in (2, 3):
        for c in combinations(range(n), size):
            if c[0] >= 4 or not all(e in graph for e in combinations(c, 2)):
                continue
            if not any(all((min(u,v), max(u,v)) in graph for u in c)
                       for v in vertices.difference(c)):
                maximal.append(set(c))
    return maximal


def _verify(case, answer, forbidden):
    """Count by direct containment in the retained set including all anchors."""
    outside = range(4, case['n'])
    anchors = set(range(4))
    profile = [0] * (len(outside) + 1)
    best = None
    witnesses = set()
    for k in range(len(outside) + 1):
        for choice in combinations(outside, k):
            retained = anchors.union(choice)
            if not any(f <= retained for f in forbidden):
                if best != k:
                    best = k
                    witnesses.clear()
                witnesses.add(_mask(choice))
                profile[k] += 1
    forced = {u for c in forbidden if len(c - anchors) == 1 for u in c - anchors}
    residual = sorted({tuple(sorted(c - anchors)) for c in forbidden
                       if len(c - anchors) == 2 and c.isdisjoint(forced)})
    pairs = sorted(map(_mask, residual))
    matching = answer['matching']
    size = _matching_size(residual, len(outside))
    used = 0
    for p in matching:
        if p not in pairs or used & p:
            raise AssertionError(('invalid matching', case, matching))
        used |= p
    deletion = None if best is None else len(outside) - best
    expected = dict(profile=profile, max_keep=best, min_delete=deletion,
                    internal=best is None, forced=_mask(forced), pairs=pairs,
                    optimal_count=len(witnesses))
    for key, value in expected.items():
        if answer[key] != value:
            raise AssertionError((key, case, value, answer[key]))
    if answer['witness'] not in (witnesses or {None}) or len(matching) != size:
        raise AssertionError(('witness or maximum matching mismatch', case, answer))
    if deletion is None:
        return None
    gap = deletion - len(forced) - size
    if gap < 0:
        raise AssertionError(('invalid lower bound', case, answer))
    return gap


def _cases(m, cone):
    n = m + 4
    vertices = range(4, n) if cone else range(n)
    for edges in _graphs(vertices, 3 if cone else 4):
        if cone:
            # A maximal edge at the apex corresponds to an isolated base
            # vertex. Every base edge gives one maximal triangle at the apex.
            isolates = set(vertices) - {x for e in edges for x in e}
            forbidden = [{0, u} for u in isolates] + [{0, u, v} for u, v in edges]
            edges = [(0, v) for v in vertices] + edges
        else:
            forbidden = _literal(n, edges)
        yield dict(n=n, edges=list(map(list, edges)), anchors=[0,1,2,3],
                   family='catalog_cone' if cone else 'catalog_all'), forbidden


def census(check, progress):
    """Call check on up to 256 cases at a time and verify every returned result."""
    catalogues = {}
    example = None
    minimal_count = 0
    total = 0
    for cone in (False, True):
        table = []
        key = 'triangle_free_cones' if cone else 'all_k4_free'
        for m in range(7 if cone else 3):
            order = m if cone else 4 + m
            inputs = 1 << (order * (order - 1) // 2)
            internal = forced_cases = count = 0
            gaps = Counter()
            for entries in _batches(_cases(m, cone)):
                cases = [case for case, _ in entries]
                results = check(cases)
                if len(results) != len(entries):
                    raise AssertionError('catalogue result count mismatch')
                for (case, forbidden), answer in zip(entries, results):
                    gap = _verify(case, answer, forbidden)
                    count += 1
                    forced_cases += bool(answer['forced'])
                    if gap is None:
                        internal += 1
                        continue
                    gaps[str(gap)] += 1
                    if cone and gap > 0:
                        base = [e for e in case['edges'] if e[0] >= 4]
                        if example is None:
                            example = dict(outside=m, base_edges=base, gap=gap,
                                           profile=answer['profile'], matching=answer['matching'],
                                           forced=answer['forced'], witness=answer['witness'],
                                           min_delete=answer['min_delete'])
                        if m == example['outside']:
                            minimal_count += 1
                if count % 8192 == 0:
                    progress(f'{key} n={m+4}: {count:,} checked so far')
            total += count
            table.append(dict(n=m+4, outside=m, inputs=inputs, checked=count,
                              excluded=inputs-count, internal=internal,
                              with_forced=forced_cases, gaps=dict(sorted(gaps.items()))))
            progress(f'{key} n={m+4}: {count:,}/{inputs:,} checked, gaps {dict(gaps)}')
        catalogues[key] = table
    if example is None:
        raise AssertionError('expected a positive matching gap in the cone catalogue')
    return dict(catalogues, checked=total, first_positive_cone=example,
                minimal_positive_cone_count=minimal_count,
                scope='Labelled graphs, fixed anchors 0..3. Two overlapping catalogues.',
                gap='Minimum deletions minus forced count minus maximum matching size. '
                    'Internal violations excluded from gap histograms.',
                conclusion=f"Smallest positive gap among these triangle-free cones occurs "
                           f"with {example['outside']} outside vertices. "
                           f"{minimal_count} labelled bases at that order attain a positive gap.")
