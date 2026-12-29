import unittest
from unittest.mock import patch
from rc13.workbench import evaluate
from rc13.gate02 import job

class WorkbenchTests(unittest.TestCase):
    def test_returns_verified_native_result(self):
        j=job("anchor",6,[(0,4),(1,5)],1)
        result=dict(kind="anchor",n=6,anchors=15,outside_size=1,deletion_budget=1,
                    forced=48,matching=[],internal=False,lower_bound=2,method="certificate",
                    status="EXHAUSTED",witness=None,nodes=0)
        with patch("rc13.workbench.run_batch",return_value={"results":[result]}):
            actual=evaluate(j)
            self.assertTrue(actual["verified"])
            self.assertEqual(actual["native"]["method"],"certificate")
        with patch("rc13.workbench.run_batch",return_value={"results":[dict(result,lower_bound=999)]}):
            with self.assertRaises(AssertionError): evaluate(j)
    def test_no_fallback(self):
        j=job("graph",5,[],3)
        with patch("rc13.workbench.run_batch",side_effect=RuntimeError("no Rust")):
            with self.assertRaises(RuntimeError): evaluate(j)
