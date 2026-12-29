"""Independent exhaustive checks for the small, hand-solvable controls."""
import unittest
from itertools import combinations
from corpus04 import controls, sample


def projected(g):
    vertices = range(g['n'])
    anchors = set(g['anchors'])
    edges = {tuple(edge) for edge in g['edges']}
    triangles = [set(t) for t in combinations(vertices, 3)
                 if set(combinations(t, 2)) <= edges]
    maximal = triangles + [set(e) for e in edges
                           if not any(set(e) <= t for t in triangles)]
    return [c - anchors for c in maximal if c & anchors]


def max_packing(pairs, used=frozenset()):
    if not pairs:
        return 0
    edge = pairs[-1]
    best = max_packing(pairs[:-1], used)
    if edge.isdisjoint(used):
        best = max(best, 1+max_packing(pairs[:-1], used | edge))
    return best


class Corpus04Tests(unittest.TestCase):
    def validate(self, g):
        n, anchors, edges = g['n'], g['anchors'], g['edges']
        self.assertTrue(4 <= n <= 20)
        self.assertEqual(len(anchors), 4)
        self.assertEqual(anchors, sorted(set(anchors)))
        self.assertTrue(set(anchors) <= set(range(n)))
        tuples = [tuple(e) for e in edges]
        self.assertEqual(tuples, sorted(set(tuples)))
        self.assertTrue(all(0 <= a < b < n for a, b in tuples))
        edge_set = set(tuples)
        self.assertFalse(any(all(e in edge_set for e in combinations(t, 2))
                             for t in combinations(range(n), 4)))

    def test_controls(self):
        for g in controls():
            with self.subTest(family=g['family']):
                self.validate(g)
                constraints = projected(g)
                outside = set(range(g['n'])) - set(g['anchors'])
                optimum = next((k for k in range(len(outside)+1)
                                for removed in combinations(outside, k)
                                if all(c.intersection(removed) for c in constraints)), None)
                self.assertEqual(optimum, g['expected_min'])
                forced = set().union(*(p for p in constraints if len(p) == 1))
                pairs = [p for p in constraints if len(p) == 2 and not p & forced]
                self.assertEqual(max_packing(pairs), g['expected_matching'])

    def test_samples(self):
        sizes = set()
        for seed in range(120):
            g = sample(seed)
            self.assertEqual(g, sample(seed))
            self.validate(g)
            self.assertTrue(12 <= g['n'] <= 20)
            sizes.add(g['n'])
            self.assertNotIn(set(), projected(g))
        self.assertEqual(sizes, set(range(12, 21)))

    def test_seed(self):
        for seed in (-2, True, '1', 1.5):
            with self.assertRaises(ValueError):
                sample(seed)
