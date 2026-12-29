import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from compare04 import check, update
from corpus04 import controls
from cover04 import solve
from math_sprint import BATCH, audit_stats, package, prepare, reflect


def simulated(ref):
    used = count = 0
    for pair in ref['pairs']:
        if not pair & used:
            used |= pair
            count += 1
    fields = ('profile','witness','internal','forced','pairs')
    return dict({k:ref[k] for k in fields}, worker=0, matching=len(ref['matching']),greedy=count)


class SprintTests(unittest.TestCase):
    def test_corruption(self):
        for case in controls():
            ref = solve(case['n'],case['edges'],case['anchors'])
            row = simulated(ref)
            self.assertEqual(check(case,row),ref)
            for k in ('matching','profile','greedy','internal','forced','pairs','witness'):
                with self.assertRaises(ValueError):
                    check(case,dict(row, **{k:"wrong"}))

    def test_seed_reconstruction_and_relabel(self):
        cases,refs,_,_ = prepare(0)
        state = dict(next=BATCH, batches=1, relabels=1, families={})
        for seed,(case,ref) in enumerate(zip(cases,refs)):
            row = simulated(ref)
            check(case,row,ref)
            update(state['families'],seed,case,row,ref)
            rev = reflect(case)
            self.assertEqual(solve(rev['n'],rev['edges'],rev['anchors'])['profile'],ref['profile'])
        audit_stats(json.loads(json.dumps(state)))
        state['next'] += 1
        with self.assertRaises(ValueError):
            audit_stats(state)

    def test_private_audit_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            d = root/'run'
            d.mkdir()
            (root/'unrelated').write_text('excluded')
            (d/'summary.json').write_bytes(b'{}')
            with zipfile.ZipFile(package(d)) as z:
                self.assertEqual(set(z.namelist()),{'summary.json','manifest.json'})
                self.assertEqual(json.loads(z.read('manifest.json'))['summary.json'],
                                 hashlib.sha256(b'{}').hexdigest())

    def test_progress_preserves_telemetry_timestamp(self):
        from research04 import progress_row
        row = progress_row({"cpu_pct":58, "utc":"sample"}, n=17)
        self.assertEqual((row["sample_utc"],row["n"],row["cpu_pct"]), ("sample",17,58))
        self.assertNotEqual(row["utc"], "sample")
        self.assertIsNone(progress_row({},n=3)["sample_utc"])
