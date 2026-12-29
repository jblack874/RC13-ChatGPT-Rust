"""Whole-graph proof replay, tamper tests and exhaustive small order checks."""

from itertools import combinations
import unittest

from cert04 import solve, verify


C5 = dict(n=5, edges=[[0, 1], [1, 2], [2, 3], [3, 4], [0, 4]], expected=2)


def answer(witness, upper, proof, nodes=None):
    return dict(lower=witness.bit_count(), upper=upper, witness=witness,
                nodes=len(proof) if nodes is None else nodes, proof=proof)


class ProofTests(unittest.TestCase):
    def test_empty_and_isolated(self):
        for n in (0, 1, 5, 20):
            case = dict(n=n, edges=[])
            full = (1 << n) - 1
            self.assertEqual(verify(case, answer(full, n, [[full, 0]])), "CERTIFIED")
            self.assertEqual(solve(case), n)

    def test_odd_cycle_bounds(self):
        partial = answer(5, 3, [[31, 0]])
        self.assertEqual(verify(C5, partial), "HOLD_BUDGET")
        exact = answer(5, 2, [[30, 0], [29, 0], [31, 3]], nodes=9)
        exact.update(expanded=1, worker=0)
        self.assertEqual(verify(C5, exact), "CERTIFIED")
        self.assertEqual(solve(C5), 2)

    def test_original_constraints_and_packing_order(self):
        # Edges of the original triangle are not forbidden in child states.
        tri = dict(n=3, edges=[[0, 1], [0, 2], [1, 2]])
        rows = [[6, 0], [5, 0], [3, 0], [7, 7]]
        self.assertEqual(verify(tri, answer(3, 2, rows)), "CERTIFIED")
        mixed = dict(n=5, edges=tri["edges"] + [[0, 3], [1, 4]])
        self.assertEqual(verify(mixed, answer(28, 3, [[31, 0]])), "CERTIFIED")
        # Sorting by increasing mask takes the middle of a path first.
        path = dict(n=4, edges=[[0, 1], [0, 2], [1, 3]])
        self.assertEqual(verify(path, answer(12, 3, [[15, 0]])), "HOLD_BUDGET")
        with self.assertRaises(ValueError):
            verify(path, answer(12, 2, [[15, 0]]))

    def test_split_with_isolates(self):
        case = dict(n=6, edges=[[0, 1], [0, 2], [1, 2], [3, 4]])
        rows = [[7, 0], [24, 0], [63, -1]]
        self.assertEqual(verify(case, answer(43, 4, rows)), "CERTIFIED")
        self.assertEqual(solve(case), 4)
        for proof in (rows[1:], [[7, 0], [24, 0], [32, 0], [63, -1]],
                      [[7, 0], [56, 0], [63, -1]]):
            with self.assertRaises(ValueError):
                verify(case, answer(43, 4, proof))

    def test_shared_postorder_child(self):
        case = dict(n=4, edges=[[0, 1], [1, 2], [2, 3], [0, 3]])
        rows = [[12, 0], [10, 0], [14, 6], [5, 0], [13, 9], [15, 3]]
        self.assertEqual(verify(case, answer(5, 2, rows)), "CERTIFIED")

    def test_tampered_answers(self):
        rows = [[30, 0], [29, 0], [31, 3]]
        good = answer(5, 2, rows, nodes=7)
        for field, value in (("lower", 1), ("upper", 3), ("witness", 3),
                             ("witness", 33), ("nodes", 2), ("nodes", True),
                             ("upper", 2.0), ("proof", None), ("expanded", 2),
                             ("worker", -1)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                verify(C5, dict(good, **{field: value}))
        for proof in ([], rows[:-1], rows[1:], rows[::-1], [[7, 0]] + rows,
                      [[30, 0]] + rows, [[31, -1]], [[31, -2]], [[31, 5]],
                      [[31, True]], [[31, 0.0]], [[32, 0]], [[-1, 0]], [[31]],
                      [[30, 3], [29, 0], [31, 3]]):
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                verify(C5, dict(good, proof=proof))
        with self.assertRaises(ValueError):
            verify(dict(C5, expected=4), answer(5, 3, [[31, 0]]))
        self.assertEqual(verify(dict(C5, expected=None), good), "CERTIFIED")

    def test_graph_validation(self):
        for case in (dict(n=21, edges=[]), dict(n=True, edges=[]),
                     dict(n=5, edges=[[0, 0]]), dict(n=5, edges=[[2, 1]]),
                     dict(n=5, edges=[[0, 1], [0, 1]]), dict(n=5, edges=[[0, 5]]),
                     dict(n=4, edges=list(combinations(range(4), 2)))):
            with self.assertRaises(ValueError):
                solve(case)
            with self.assertRaises(ValueError):
                verify(case, answer(0, 0, [[0, 0]]))

    def test_complete_tripartite(self):
        parts = [range(6), range(6, 13), range(13, 20)]
        case = dict(n=20, edges=[[u, v] for a, b in combinations(parts, 2)
                                 for u in a for v in b])
        self.assertEqual(solve(case), 14)
        full = (1 << 20) - 1
        self.assertEqual(verify(case, answer(full ^ 63, 14, [[full, 0]])), "CERTIFIED")

    def test_all_labeled_order_five(self):
        # Independently enumerate complete vertex sets, then remove subcliques.
        vertices = range(5)
        pairs = list(combinations(vertices, 2))
        subsets = [frozenset(s) for size in range(6) for s in combinations(vertices, size)]
        for code in range(1 << len(pairs)):
            edges = [e for i, e in enumerate(pairs) if code & (1 << i)]
            case = dict(n=5, edges=edges)
            cliques = [s for s in subsets if len(s) >= 2 and
                       all(e in edges for e in combinations(sorted(s), 2))]
            if any(len(s) >= 4 for s in cliques):
                with self.assertRaises(ValueError):
                    solve(case)
                continue
            forbidden = [s for s in cliques if not any(s < t for t in cliques)]
            best = max(len(s) for s in subsets if not any(t <= s for t in forbidden))
            self.assertEqual(solve(case), best, case)


if __name__ == "__main__":
    unittest.main()
