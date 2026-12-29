"""Small-instance checks using literal clique maximality and subset enumeration."""
from itertools import combinations
from math import comb
from random import Random
import unittest

from cover04 import solve


def mask(vertices):
    return sum(1 << v for v in vertices)


def literal(n, edges, anchors):
    """Set-based reference, independent of the projection and DP code."""
    vertices = set(range(n))
    a = set(anchors)
    links = {frozenset(e) for e in edges}

    def clique(c):
        return all(frozenset(e) in links for e in combinations(c, 2))

    if any(clique(c) for c in combinations(vertices, 4)):
        return None
    forbidden = []
    for k in (2, 3):
        for c in map(set, combinations(vertices, k)):
            if c & a and clique(c) and not any(clique(c | {v}) for v in vertices - c):
                forbidden.append(c)
    valid = []
    profile = [0] * (n - 3)
    for k in range(n - 3):
        for selection in combinations(vertices - a, k):
            if not any(c <= (a | set(selection)) for c in forbidden):
                profile[k] += 1
                valid.append(mask(selection))
    forced = {v for c in forbidden if len(c - a) == 1 for v in c - a}
    pairs = sorted({mask(c - a) for c in forbidden if len(c - a) == 2 and not (c & forced)})
    for size in range((n - 4) // 2, -1, -1):
        if any(sum(group) == _union(group) for group in combinations(pairs, size)):
            return valid, profile, mask(forced), pairs, size


def _union(edges):
    union = 0
    for e in edges:
        union |= e
    return union


def cone(m):
    return [(0, v) for v in range(4, m + 4)] + [
        (4 + i, 4 + ((i + 1) % m)) for i in range(m)
    ]


class CoverTests(unittest.TestCase):
    def compare(self, n, edges, anchors):
        expected = literal(n, edges, anchors)
        if expected is None:
            with self.assertRaises(ValueError):
                solve(n, edges, anchors)
            return
        good, profile, forced, pairs, match = expected
        got = solve(n, edges, anchors)
        self.assertEqual(got['profile'], profile)
        self.assertEqual(got['internal'], not good)
        self.assertEqual(got['forced'], forced)
        self.assertEqual(got['pairs'], pairs)
        self.assertEqual(len(got['matching']), match)
        self.assertTrue(set(got['matching']) <= set(pairs))
        self.assertEqual(_union(got['matching']).bit_count(), 2 * match)
        if good:
            best = max(v.bit_count() for v in good)
            self.assertEqual(got['witness'], min(v for v in good if v.bit_count() == best))
            self.assertEqual(got['max_keep'], best)
            self.assertEqual(got['min_delete'], n - 4 - best)
            self.assertEqual(got['optimal_count'], profile[best])
            self.assertGreaterEqual(got['min_delete'], forced.bit_count() + match)
        else:
            self.assertIsNone(got['witness'])
            self.assertIsNone(got['min_delete'])
            self.assertIsNone(got['max_keep'])
            self.assertEqual(got['optimal_count'], 0)

    def test_all_labelled_small_graphs(self):
        for n in (4, 5):
            edges = list(combinations(range(n), 2))
            for i in range(1 << len(edges)):
                self.compare(n, [e for j, e in enumerate(edges) if i & (1 << j)], range(4))

    def test_sampled(self):
        rng = Random(13004)
        for n in range(6, 12):
            for _ in range(36):
                edges = [e for e in combinations(range(n), 2) if rng.random() < 0.29]
                anchors = rng.sample(range(n), 4)
                self.compare(n, edges, anchors)

    def test_cycle_gap(self):
        for m in range(4, 17):
            got = solve(m + 4, cone(m), range(4))
            self.assertEqual(got['max_keep'], m // 2)
            self.assertEqual(got['min_delete'] - len(got['matching']), m % 2)
            self.assertEqual(got['optimal_count'], m if m % 2 else 2)
            expected = [m * comb(m - k, k) // (m - k) if k <= m // 2 else 0
                        for k in range(m + 1)]
            self.assertEqual(got['profile'], expected)
            self.assertEqual(got, solve(m + 4, reversed(cone(m)), [2, 1, 3, 0]))

    def test_internal_and_forced(self):
        self.compare(9, cone(5) + [(1, 4), (2, 3)], range(4))
        self.compare(9, cone(5) + [(1, 4)], range(4))
        self.compare(8, [(0, 1), (1, 4), (0, 4), (3, 7)], range(4))

    def test_isolates(self):
        self.assertEqual(solve(20, [], range(4))['profile'], [comb(16, k) for k in range(17)])

    def test_invalid(self):
        cases = [(8, list(combinations(range(4, 8), 2)), range(4)),
                 (4, [(0, 1), (1, 0)], range(4)), (4, [(0, 0)], range(4)),
                 (4, [(1, 4)], range(4)), (4, [], [1, 1, 2, 3]),
                 (4, [], [True, 0, 2, 3]), (4, [], [0, 1, 3]), (4, None, range(4)),
                 (3, [], range(4)), (21, [], range(4))]
        for args in cases:
            with self.assertRaises(ValueError):
                solve(*args)


if __name__ == '__main__':
    unittest.main()
