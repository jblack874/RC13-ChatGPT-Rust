"""Adversarial and oracle checks for the root-only DEV05 change."""

import unittest

import cert04
import cert05
import whole04


PATH = dict(n=4, edges=[[0, 1], [0, 2], [1, 3]], expected=2)
CYCLE = dict(n=5, edges=[[0, 1], [1, 2], [2, 3], [3, 4], [0, 4]], expected=2)
LEAF = dict(nodes=1, expanded=0, lower=2, upper=2, witness=12, proof=[[15, -2]])


class RootPackingTests(unittest.TestCase):
    def test_strict_root(self):
        # The first baseline edge (0,1) blocks both disjoint end edges.
        self.assertEqual(cert05.bounds(PATH), (3, 2))
        self.assertEqual(cert05.greedy(PATH), 12)
        self.assertEqual(cert05.verify(PATH, LEAF), "CERTIFIED")
        with self.assertRaises(ValueError):
            cert04.verify(PATH, LEAF)
        old = dict(LEAF, upper=3, proof=[[15, 0]])
        self.assertEqual(cert05.verify(PATH, old), "HOLD_BUDGET")

    def test_open_interval(self):
        case = dict(n=9, edges=PATH["edges"] + [[u+4, v+4] for u, v in CYCLE["edges"]],
                    expected=4)
        self.assertEqual(cert05.bounds(case), (6, 5))
        answer = dict(LEAF, lower=4, upper=5, witness=332, proof=[[511, -2]])
        self.assertEqual(cert05.verify(case, answer), "HOLD_BUDGET")
        with self.assertRaises(ValueError):
            cert05.verify(case, dict(answer, status="CERTIFIED"))

    def test_mixed_cliques_and_ties(self):
        # Two disjoint triangles connected by an edge. Counting vertices
        # instead of intersecting masks would put the bridge first.
        graph = dict(n=6, edges=[(0, 2), (0, 3), (2, 3), (1, 5), (1, 4), (0, 1), (4, 5)])
        self.assertEqual(cert05.bounds(graph), (5, 4))
        self.assertEqual(cert05.greedy(graph), 60)
        # Equal scores must prefer the smaller clique before the lower mask.
        graph = dict(n=8, edges=[(4, 7), (0, 2), (1, 6), (1, 2), (1, 3), (3, 4),
                                 (5, 7), (2, 6), (2, 5), (2, 3), (1, 4), (5, 6),
                                 (0, 4), (0, 7), (0, 6), (3, 5)])
        self.assertEqual(cert05.bounds(graph), (6, 5))

    def test_weaker_alternate_is_discarded(self):
        graph = dict(n=7, edges=[(0, 2), (4, 6), (1, 2), (0, 3), (0, 5),
                                 (1, 6), (3, 5), (3, 4), (2, 3), (2, 4)])
        self.assertEqual(cert05.bounds(graph), (4, 4))
        with self.assertRaises(ValueError):
            cert05.verify(graph, dict(LEAF, witness=58, lower=4, upper=4, proof=[[127, -2]]))

    def test_no_special_descendants(self):
        answer = dict(LEAF, nodes=3, expanded=1, witness=5, proof=[[30, 0], [29, 0], [31, 3]])
        self.assertEqual(cert05.verify(CYCLE, answer), "CERTIFIED")
        with self.assertRaises(ValueError):
            cert05.verify(CYCLE, dict(answer, proof=[[30, -2], [29, 0], [31, 3]]))
        with self.assertRaises(ValueError):
            cert05.verify(CYCLE, dict(LEAF, witness=20, upper=3, proof=[[31, -2]]))

    def test_reject_tampering(self):
        for change in (dict(nodes=2), dict(nodes=True), dict(expanded=1), dict(expanded=False),
                       dict(lower=1), dict(upper=3), dict(upper=2.0), dict(witness=3),
                       dict(witness=9), dict(worker=64), dict(status="HOLD_BUDGET"),
                       dict(proof=[[14, -2]]), dict(proof=[[15, -2.0]]),
                       dict(proof=[[15, -2], [15, -2]]), dict(proof=[[15, -3]])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                cert05.verify(PATH, dict(LEAF, **change))
        for key in LEAF:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                cert05.verify(PATH, {k: v for k, v in LEAF.items() if k != key})
        for expected in (1, 3, 2.0):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                cert05.verify(dict(PATH, expected=expected), LEAF)

    def test_controls_and_seeded_oracle(self):
        for case in [*whole04.controls(), *(whole04.sample(i) for i in range(120))]:
            old, upper = cert05.bounds(case)
            witness = cert05.greedy(case)
            lower = witness.bit_count()
            optimum = cert04.solve(case)
            self.assertLessEqual(lower, optimum)
            self.assertLessEqual(optimum, upper)
            self.assertLessEqual(upper, old)
            proof = [[(1 << case["n"]) - 1, -2 if upper < old else 0]]
            answer = dict(LEAF, lower=lower, upper=upper, witness=witness, proof=proof)
            status = "CERTIFIED" if lower == upper else "HOLD_BUDGET"
            self.assertEqual(cert05.verify(case, answer), status)


if __name__ == "__main__":
    unittest.main()
