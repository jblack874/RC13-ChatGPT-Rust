"""Independent tests of the unanchored graph generators and known optima."""
import unittest
from itertools import combinations

from whole04 import controls, examples, sample


def _brute(graph):
    """Enumerate all cliques and all retained subsets on a small original graph."""
    vertices = range(graph['n'])
    edges = set(map(tuple, graph['edges']))
    cliques = [set(group) for k in range(2, len(vertices) + 1)
               for group in combinations(vertices, k)
               if all(pair in edges for pair in combinations(group, 2))]
    maximal = [a for a in cliques if not any(a < b for b in cliques)]
    for size in range(len(vertices), -1, -1):
        for kept in combinations(vertices, size):
            if not any(c.issubset(kept) for c in maximal):
                return size
    raise AssertionError('the empty subset should always be feasible')


class WholeGraphTests(unittest.TestCase):
    def validate(self, graph):
        n, edges = graph['n'], graph['edges']
        self.assertTrue(0 <= n <= 20)
        self.assertTrue(graph['family'])
        self.assertTrue(all(type(e) is list and len(e) == 2 for e in edges))
        self.assertTrue(all(0 <= u < v < n for u, v in edges))
        pairs = set(map(tuple, edges))
        self.assertEqual(edges, [list(pair) for pair in sorted(pairs)])
        self.assertFalse(any(all(pair in pairs for pair in combinations(group, 2))
                             for group in combinations(range(n), 4)))

    def test_controls(self):
        cases = list(controls())
        self.assertTrue({0, 1, 20} <= {g['n'] for g in cases})
        self.assertEqual(len(cases), len({g['family'] for g in cases}))
        for graph in cases:
            with self.subTest(family=graph['family']):
                self.validate(graph)
                self.assertTrue(graph['reason'])
                self.assertIs(type(graph['expected']), int)
                self.assertTrue(0 <= graph['expected'] <= graph['n'])
                if graph['n'] <= 12:
                    self.assertEqual(_brute(graph), graph['expected'])

    def test_nonmonotonicity(self):
        signs = set()
        for item in examples():
            self.assertTrue(item['reason'])
            before, after = item['before'], item['after']
            for graph in (before, after):
                self.validate(graph)
                self.assertTrue(graph['reason'])
                self.assertEqual(graph['expected'], _brute(graph))
            self.assertEqual(before['n'], after['n'])
            self.assertLess(set(map(tuple, before['edges'])), set(map(tuple, after['edges'])))
            self.assertEqual(len(after['edges']), len(before['edges']) + 1)
            change = after['expected'] - before['expected']
            signs.add((change > 0) - (change < 0))
        self.assertEqual(signs, {-1, 1})

    def test_seeded_families(self):
        orders, families = set(), set()
        for seed in range(132):
            graph = sample(seed)
            with self.subTest(seed=seed):
                self.assertEqual(graph, sample(seed))
                self.validate(graph)
                n, family = graph['n'], graph['family']
                orders.add(n)
                families.add(family)
                degrees = [sum(i in e for e in graph['edges']) for i in range(n)]
                if family == 'cubic_two_cycles':
                    self.assertEqual(set(degrees), {3})
                if family == 'regular_cycle_square':
                    self.assertEqual(set(degrees), {4})
                if family == 'triangle_rich_tripartite':
                    pairs = set(map(tuple, graph['edges']))
                    self.assertGreaterEqual(sum(all(e in pairs for e in combinations(t, 2))
                                                for t in combinations(range(n), 3)), n // 3)
        self.assertEqual(orders, set(range(10, 21)))
        self.assertEqual(len(families), 6)

    def test_seed_validation(self):
        for seed in (False, -1, None, 0.0, '19'):
            with self.assertRaises(ValueError):
                sample(seed)
