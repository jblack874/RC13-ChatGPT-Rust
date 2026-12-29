import unittest
from collections import Counter
from rc13.dev02 import normalize,anchor_oracle,oracle,verify_result,make_request
from rc13.gate02 import job,cases
from rc13.benchmark import workload

class Dev02Tests(unittest.TestCase):
    def test_anchor_internal(self):
        j=job("anchor",6,[(0,1)],0,0)
        r=anchor_oracle(j)
        self.assertTrue(r["internal"])
        self.assertEqual(r["status"],"EXHAUSTED")
        self.assertEqual(r["projected"],[0])
    def test_forced_and_residual(self):
        r=anchor_oracle(job("anchor",6,[(0,4),(1,5)],1,0))
        self.assertEqual(r["forced"],48)
        self.assertEqual(r["status"],"EXHAUSTED")
        r=anchor_oracle(job("anchor",6,[(0,4),(0,5),(4,5)],1))
        self.assertEqual(r["residual"],[48])
        self.assertEqual(r["status"],"FOUND")
        self.assertIn(r["witness"],(16,32))
    def test_k4_scope(self):
        j=job("anchor",4,[(0,1),(0,2),(0,3),(1,2),(1,3),(2,3)],0)
        self.assertEqual(oracle(j)["status"],"NOT_APPLICABLE")
    def test_request_and_limits(self):
        j=job("anchor",6,[(0,4),(0,5),(4,5)],1)
        _,wire=make_request([j],1)
        self.assertEqual(wire,"RC13_BATCH_V2 1 1\nA 6 1 10000 15 3 0 4 0 5 4 5\n")
        with self.assertRaises(ValueError): make_request([j],9)
        with self.assertRaises(ValueError): normalize(dict(j,anchors=[0,1,2,2]))
        with self.assertRaises(ValueError): make_request([dict(j,budget=1_000_000)]*3)
        with self.assertRaises(ValueError): normalize(dict(j,k=3))
    def test_certificate_rejects_false_claim(self):
        j=job("anchor",6,[(0,4),(0,5),(4,5)],2,0)
        e=anchor_oracle(j)
        actual=dict(kind="anchor",n=6,anchors=15,outside_size=2,deletion_budget=0,
                    forced=0,matching=[48],internal=False,lower_bound=1,
                    method="certificate",status="EXHAUSTED",witness=None,nodes=0)
        verify_result(j,actual,e)
        for bad in (dict(actual,matching=[48,48]),dict(actual,matching=[16]),dict(actual,lower_bound=2),
                    dict(actual,status="FOUND",witness=48),dict(actual,nodes=1)):
            with self.subTest(bad=bad),self.assertRaises(AssertionError): verify_result(j,bad,e)
    def test_hold_and_witness(self):
        j=job("anchor",6,[(0,4),(0,5),(4,5)],1,0)
        e=oracle(j)
        actual=dict(kind="anchor",n=6,anchors=15,outside_size=1,deletion_budget=1,forced=0,
                    matching=[48],internal=False,lower_bound=1,method="search",status="HOLD_BUDGET",witness=None,nodes=0)
        verify_result(j,actual,e)
        with self.assertRaises(AssertionError): verify_result(j,dict(actual,status="EXHAUSTED"),e)
        j=dict(j,budget=100)
        verify_result(j,dict(actual,status="FOUND",witness=32,nodes=2),e,require_complete=True)
        with self.assertRaises(AssertionError): verify_result(j,dict(actual,status="FOUND",witness=1,nodes=2),e)
    def test_corpus(self):
        counts=Counter()
        for j in cases():
            r=oracle(j)
            counts[j["kind"]]+=1
            counts[r["status"]]+=1
            if j["kind"]=="anchor" and r["status"]=="FOUND":
                self.assertEqual(r["witness"].bit_count(),j["k"])
        self.assertGreater(counts["anchor"],1000)
        self.assertGreater(counts["graph"],100)
        for status in ("FOUND","EXHAUSTED","NOT_APPLICABLE"):
            self.assertGreater(counts[status],0)
        self.assertEqual(len(workload()),64)

if __name__=="__main__":
    unittest.main()
