"""Direct finite checks on single-edge additions and retained witnesses."""
import json
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

from transitions04 import _order, run


def _literal(n):
    """Build maximal cliques by strict inclusion, then enumerate retained sets."""
    vertices = range(n)
    pairs = list(combinations(vertices, 2))
    subsets = [set(t) for size in range(n + 1) for t in combinations(vertices, size)]
    optima = {}
    for size in range(len(pairs) + 1):
        for group in combinations(pairs, size):
            edges = frozenset(group)
            cliques = [s for s in subsets if len(s) >= 2
                       and edges.issuperset(combinations(sorted(s), 2))]
            if any(len(s) >= 4 for s in cliques):
                continue
            maximal = [s for s in cliques if not any(s < t for t in cliques)]
            choices = [s for s in subsets if not any(c <= s for c in maximal)]
            best = max(map(len, choices))
            masks = {sum(1 << i for i in s) for s in choices if len(s) == best}
            optima[edges] = best, masks
    return pairs, optima


class TransitionTests(unittest.TestCase):
    def test_additions_by_missing_edge(self):
        for n in range(6):
            with self.subTest(n=n):
                pairs, optima = _literal(n)
                counts = Counter()
                for edges, (before, _) in optima.items():
                    for edge in set(pairs) - edges:
                        after = edges | {edge}
                        if after in optima:
                            counts[str(optima[after][0] - before)] += 1
                row, examples = _order(n)
                self.assertEqual(row['checked_graphs'], len(optima))
                self.assertEqual(row['total_additions'], sum(counts.values()))
                self.assertEqual(Counter(row['delta_counts']), counts)
                for example in examples.values():
                    before = frozenset(map(tuple, example['before']['edges']))
                    after = frozenset(map(tuple, example['after']['edges']))
                    self.assertEqual(after, before | {tuple(example['added_edge'])})
                    self.assertEqual(len(after), len(before) + 1)
                    for key, group in [('before', before), ('after', after)]:
                        best, witnesses = optima[group]
                        self.assertEqual(example[key]['optimum'], best)
                        self.assertIn(example[key]['witness'], witnesses)

    def test_all_orders_and_report(self):
        with patch.object(Path, 'mkdir'), patch.object(Path, 'exists', return_value=False), \
                patch.object(Path, 'write_text', autospec=True) as write:
            summary = run(Path('audit'))
        self.assertEqual(write.call_args.args[0], Path('audit') / 'transitions.json')
        report = json.loads(write.call_args.args[1])
        self.assertEqual(summary, report['summary'])
        self.assertEqual(summary['checked_graphs'], 28659)
        self.assertEqual(summary['total_additions'], 199509)
        self.assertEqual(summary['delta_counts'], {'-1': 18045, '0': 146639, '1': 34825})
        self.assertEqual(summary['minimum_orders'], {'decrease': 2, 'increase': 4})
        self.assertEqual((summary['min_delta'], summary['max_delta']), (-1, 1))
        self.assertEqual(summary['optimum_counts_by_order'][6], [0, 0, 0, 4252, 19465, 3908, 1])
        self.assertEqual(set(report['smallest_examples']), {'decrease', 'increase'})

    def test_mismatched_catalogue(self):
        with patch.object(Path, 'exists', return_value=True), \
                patch.object(Path, 'read_text', return_value='{"orders": []}'), \
                self.assertRaisesRegex(ValueError, 'histograms disagree'):
            run(Path('audit'))
