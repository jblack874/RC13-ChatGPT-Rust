"""Exact single-edge changes in the whole-graph retention optimum.

All computations use small integers as truth tables over retained subsets.
There is no call to the optimizer, its verifier or the whole-graph census.
"""
import json
from itertools import combinations


_BOUND = (
    "For K4-free graphs before and after adding xy, the optimum changes by at most one. "
    "Every new forbidden clique contains x and y, so dropping x from an old solution "
    "gives a new solution. Only old maximal edges xw or yw can cease to be maximal, "
    "and then xyw is a new triangle. A new solution containing both endpoints already "
    "omits all such w. Otherwise drop the sole retained endpoint if present. Either "
    "way an old solution is recovered at a cost of at most one vertex."
)


def _truth_tables(n, edges):
    """Truth bit s denotes the feasibility of retaining exactly vertex mask s."""
    vertex_masks = range(1 << n)
    all_bits = (1 << len(vertex_masks)) - 1
    by_size = [0] * (n + 1)
    for s in vertex_masks:
        by_size[s.bit_count()] |= 1 << s
    bits = {pair: 1 << i for i, pair in enumerate(edges)}

    def required(group):
        return sum(bits[p] for p in combinations(group, 2))

    def avoiding(group):
        mask = sum(1 << v for v in group)
        return sum(1 << s for s in vertex_masks if s & mask != mask)

    reject = [required(t) for t in combinations(range(n), 4)]
    triangles = [(required(t), avoiding(t)) for t in combinations(range(n), 3)]
    edge_tests = {bit: avoiding(e) for e, bit in bits.items()}
    table = [None] * (1 << len(edges))
    for code in range(len(table)):
        if any(code & clique == clique for clique in reject):
            continue
        feasible = all_bits
        unsupported = code
        for tri, keep in triangles:
            if code & tri == tri:
                feasible &= keep
                unsupported &= ~tri
        while unsupported:
            bit = unsupported & -unsupported
            feasible &= edge_tests[bit]
            unsupported ^= bit
        top = next(feasible & group for group in reversed(by_size) if feasible & group)
        witness = (top & -top).bit_length() - 1
        table[code] = feasible, witness
    return table


def _record(n, edges, code, witness):
    return dict(n=n, edge_code=code, edges=[list(e) for i, e in enumerate(edges)
                                            if code & (1 << i)],
                optimum=witness.bit_count(), witness=witness)


def _order(n):
    edges = list(combinations(range(n), 2))
    table = _truth_tables(n, edges)
    histogram = [0] * (n + 1)
    deltas = {'-1': 0, '0': 0, '1': 0}
    examples = {}
    # Deleting any edge of a K4-free graph stays K4-free. Reverse each such
    # deletion to enumerate each allowed directed addition exactly once.
    for after, entry in enumerate(table):
        if entry is None:
            continue
        new_feasible, new = entry
        histogram[new.bit_count()] += 1
        pending = after
        while pending:
            bit = pending & -pending
            pending ^= bit
            before = after ^ bit
            old_feasible, old = table[before]
            x, y = edges[bit.bit_length() - 1]
            endpoints = (1 << x) | (1 << y)
            forward = old & ~(1 << x)
            reverse = new if new & endpoints == endpoints else new & ~endpoints
            delta = new.bit_count() - old.bit_count()
            if (abs(delta) > 1 or not new_feasible & (1 << forward)
                    or not old_feasible & (1 << reverse)):
                raise ValueError(f'one-edge bound or witness transfer failed at {n}, {before}, {after}')
            deltas[str(delta)] += 1
            if delta:
                direction = 'increase' if delta > 0 else 'decrease'
                key = (before.bit_count(), before, bit)
                if direction not in examples or key < examples[direction][0]:
                    examples[direction] = (key, dict(
                        n=n, delta=delta, added_edge=[x, y],
                        before=_record(n, edges, before, old),
                        after=_record(n, edges, after, new)))
    row = dict(n=n, checked_graphs=sum(histogram), optimum_counts_by_k=histogram,
               total_additions=sum(deltas.values()), delta_counts=deltas)
    return row, {name: pair[1] for name, pair in examples.items()}


def run(d):
    """Write transitions.json and return a JSON-compatible summary for the gate."""
    rows, examples = [], {}
    for n in range(7):
        row, first = _order(n)
        rows.append(row)
        for direction, example in first.items():
            examples.setdefault(direction, example)
    histograms = [row['optimum_counts_by_k'] for row in rows]
    census = d / 'whole_census.json'
    if census.exists():
        original = json.loads(census.read_text(encoding='utf-8'))['orders']
        if (list(range(7)) != [x['n'] for x in original]
                or histograms != [x['optimum_counts_by_k'] for x in original]):
            raise ValueError('whole-graph and transition histograms disagree')
    counts = {key: sum(row['delta_counts'][key] for row in rows)
              for key in ('-1', '0', '1')}
    # Cross-checked independently by enumerating missing edges on the literal
    # whole-graph catalogue, in the opposite direction from the loop above.
    if (counts != {'-1': 18045, '0': 146639, '1': 34825}
            or [row['checked_graphs'] for row in rows] != [1, 1, 2, 8, 63, 958, 27626]):
        raise ValueError('incomplete or inconsistent single-edge census')
    observed = [int(k) for k, count in counts.items() if count]
    summary = dict(checked_graphs=sum(row['checked_graphs'] for row in rows),
                   total_additions=sum(counts.values()), delta_counts=counts,
                   min_delta=min(observed), max_delta=max(observed),
                   minimum_orders={k: v['n'] for k, v in examples.items()},
                   optimum_counts_by_order=histograms)
    report = dict(summary=summary, orders=rows, smallest_examples=examples, bound=_BOUND,
                  convention=(
                      'Counts are labeled graph pairs, one per directed edge addition, '
                      'without quotienting by isomorphism. Delta is after minus before. '
                      'Edge code bit i indexes lexicographic pairs starting at zero. '
                      'Witness bit v retains vertex v. Examples minimize order, initial '
                      'edge count, initial edge code and added-edge index in sequence. '
                      'Singleton cliques impose no restriction.'))
    d.mkdir(parents=True, exist_ok=True)
    (d / 'transitions.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n',
                                         encoding='utf-8')
    return summary
