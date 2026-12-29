import unittest,tempfile,json
from pathlib import Path
from sprint import gate,save
from rc13.workbench import batch
class Sprint(unittest.TestCase):
    def test_fail_continue(self):
        with tempfile.TemporaryDirectory() as d:
            rows=[]
            self.assertFalse(gate(Path(d),rows,'expected failure',lambda:1/0))
            self.assertFalse(gate(Path(d),rows,'dependent',lambda:1,False))
            self.assertTrue(gate(Path(d),rows,'independent',lambda:1))
            self.assertEqual([r['status'] for r in rows],['FAIL','BLOCKED','PASS'])
    def test_update(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'state.json'
            for n in (0,512): save(p,dict(next=n))
            self.assertEqual(json.loads(p.read_text())['next'],512)
    def test_batch_bounds(self):
        for bad in ([],{},[{}]*33):
            with self.assertRaises(ValueError): batch(bad)
