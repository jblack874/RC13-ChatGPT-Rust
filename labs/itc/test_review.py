import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import review


def cycle(*vertices):
    return [sorted(e) for e in zip(vertices, vertices[1:] + vertices[:1])]


def rows():
    return [
        dict(canon="C01010101", aut=16, it=8, edges=cycle(0,4,1,5,2,6,3,7)),
        dict(canon="C0101.C0101", aut=64, it=8, edges=cycle(0,4,1,5)+cycle(2,6,3,7)),
        dict(canon="C010101.P01", aut=12, it=9, edges=cycle(0,4,1,5,2,6)+[[3,7]]),
    ]


def verify(items):
    return review.census(2, map(json.dumps, items))


class TestReview(unittest.TestCase):
    def test_known(self):
        review.kat()
        self.assertEqual(review.labeled(2), (90, 186))
        self.assertEqual(review.labeled(3)[0], 804168)
        self.assertEqual(verify(rows())["histogram"], {8:2, 9:1})

    def test_exhaustive_labeled_bipartite(self):
        # Enumerate every subset of the 16 cross-part edges independently.
        links = [(i,j) for i in range(4) for j in range(4,8)]
        full = count = 0
        for mask in range(1 << len(links)):
            deg = [0]*8
            for i, (u, v) in enumerate(links):
                if mask >> i & 1:
                    deg[u] += 1
                    deg[v] += 1
            if max(deg) <= 2 and all(mask >> i & 1 or max(deg[u], deg[v]) == 2
                                     for i,(u,v) in enumerate(links)):
                count += 1
                full += int(min(deg) == 2)
        self.assertEqual((full,count), review.labeled(2))

    def test_missing_duplicate(self):
        for items in [[], rows()[:2], rows()+rows()[:1]]:
            with self.assertRaises(ValueError):
                verify(items)

    def test_invalid_class(self):
        for field, value in [("it",9), ("it",8.0), ("aut",8), ("canon","x"),
                             ("edges",[]), ("edges", [[0,1]]), ("edges",[[0,8]]),
                             ("edges",[[0,4],[0,4]]), ("edges",[[True,4]]),
                             ("edges",[[0,4],[0,5],[0,6]])]:
            items = rows()
            items[0][field] = value
            with self.assertRaises(ValueError):
                verify(items)

    def test_count_and_cli(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"edges"
            r = Path(td)/"result"
            p.write_text("0 4\n")
            r.write_text('{"it":15}')
            self.assertEqual(review.check_one(2,2,p,r)["it"],15)
            for invalid in ['{"it":16}', '{"it":16,"it":15}']:
                r.write_text(invalid)
                with self.assertRaises(ValueError):
                    review.check_one(2,2,p,r)
            for lines, expected in [("",1), ("\n".join(map(json.dumps, rows())),0)]:
                p.write_text(lines)
                z = subprocess.run([sys.executable, "-I", review.__file__, "2", str(p)],
                                   capture_output=True)
                self.assertEqual(z.returncode, expected, z.stderr)


if __name__ == "__main__":
    unittest.main()
