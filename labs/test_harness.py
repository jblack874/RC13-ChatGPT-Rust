"""Portable negative controls for the experimental harness."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

if __package__:
    from .harness import Run, verify_zip, sha256_file
else:
    from harness import Run, verify_zip, sha256_file


class TestHarness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        quiet = redirect_stdout(StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.run_dir = self.root / "attempt"
        self.r = Run(self.run_dir)

    def cmd(self, source, **kwargs):
        return self.r.command([sys.executable, "-I", "-c", source], **kwargs)

    def test_subprocess_and_checkpoint(self):
        report = self.r.gate("checker", lambda: self.cmd(
            """print('{"checked": 4, "verdict": "PASS"}')""", checker=True))
        self.assertEqual(json.loads(report)["checked"], 4)
        (self.run_dir / "input.json").write_bytes(b"[]")
        (self.run_dir / "unlisted").write_bytes(b"private")
        path = self.r.finish({"test": 1}, ["input.json"])
        self.assertEqual(sha256_file(path), path.with_suffix(".sha256").read_text().split()[0])
        self.assertEqual(verify_zip(path)["status"], "PASS")
        with zipfile.ZipFile(path) as z:
            self.assertNotIn("unlisted", z.namelist())
            self.assertIn("input.json", z.namelist())
        with self.assertRaises(ValueError):
            Run(self.run_dir)
        with self.assertRaises(ValueError):
            self.r.gate("late", lambda: True)

    def test_vacuous_checkers(self):
        for data in ["", "{}", '{"checked": false}', '{"checked": 0}',
                     '{"checked": 1, "verdict": "FAIL"}', '{"checked": 2, "failures": [1]}']:
            with self.subTest(output=data), self.assertRaises(ValueError):
                self.cmd("print(" + repr(data) + ")", checker=True)
        with self.assertRaises(RuntimeError):
            self.cmd("""print('{"checked": 1}'); raise SystemExit(7)""", checker=True)

    def test_failure_isolation(self):
        calls = []
        self.r.gate("broken", lambda: False)
        self.r.gate("dependent", lambda: calls.append(1), needs=["broken"])
        self.r.gate("independent", lambda: True)
        self.assertFalse(calls)
        self.assertFalse(self.r.ok)
        result = verify_zip(self.r.finish({}))
        self.assertEqual(result["gates"], {"broken": "FAIL", "dependent": "BLOCKED",
                                            "independent": "PASS"})
        self.assertEqual(result["status"], "HOLD")

    def test_deadline(self):
        with self.assertRaises(TimeoutError):
            self.cmd("import time; time.sleep(10)", timeout=0.05)

    def test_no_gates(self):
        self.assertEqual(verify_zip(self.r.finish({}))["status"], "HOLD")

    def test_paths(self):
        for name in ["../escape", ".env", "folder/NUL", "RESULT.json", "result.JSON",
                     "audit.zip", "other:stream", "/absolute"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.r.finish({}, [name])

    def test_tamper(self):
        self.r.gate("check", lambda: True)
        path = self.r.finish({})
        with zipfile.ZipFile(path) as z:
            original = {name: z.read(name) for name in z.namelist()}
        for key, data in [("RESULT.json", b"{}"), ("GATES.jsonl", b"junk"),
                          ("../evil", b"junk"), ("SHA256.json", b"{}")]:
            with zipfile.ZipFile(self.root / "test.zip", "w") as z:
                for n, b in {**original, key: data}.items():
                    z.writestr(n, b)
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_zip(self.root / "test.zip")


if __name__ == "__main__":
    unittest.main()
