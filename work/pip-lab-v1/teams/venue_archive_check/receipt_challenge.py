"""Synthetic start-marker, frozen reviewer and character width checks."""
import runpy
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
R = runpy.run_path(str(HERE / "receipt_check.py"))
FIXTURE = runpy.run_path(str(HERE / "review_challenge.py"))


class MarkerTests(unittest.TestCase):
    def setUp(self):
        self.fixture = FIXTURE["ReviewTests"]()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.create("stopped")
        self.root = self.fixture.root
        self.report = self.fixture.review()
        self.marker = self.root / "Started.json"

    def test_exact_edges(self):
        for delta in (-10, 0):
            record = dict(seal=self.report["freeze_sha256"], time=FIXTURE["SENT"] + delta)
            self.marker.write_bytes(FIXTURE["encode"](record))
            got = R["check_marker"](self.root, self.report)
            self.assertEqual(got["started_ms"], record["time"])

    def test_early_or_late(self):
        for delta in (-11, 1):
            record = dict(seal=self.report["freeze_sha256"], time=FIXTURE["SENT"] + delta)
            self.marker.write_bytes(FIXTURE["encode"](record))
            with self.subTest(delta=delta), self.assertRaisesRegex(ValueError, "outside"):
                R["check_marker"](self.root, self.report)

    def test_wrong_seal(self):
        self.marker.write_bytes(FIXTURE["encode"](dict(seal="0"*64, time=FIXTURE["SENT"])))
        with self.assertRaisesRegex(ValueError, "different start seal"):
            R["check_marker"](self.root, self.report)

    def test_widths(self):
        for value, valid in [("1e+001", True), ("1e+0001", False), ("1"*72, True), ("1"*73, False)]:
            body = FIXTURE["encode"]({"code": "200000", "data": [["1753401600", value, "1", "2", "1", "1", "1"]]})
            (self.root / "raw" / "BNB-0.json").write_bytes(body)
            page = {"state": "ok", "file": "BNB-0.json", "raw_sha256": FIXTURE["digest"](body)}
            report = {"ledger": [page], "rows": 1}
            with self.subTest(value=value):
                if valid:
                    got = R["check_numeric_widths"](self.root, report)
                    self.assertEqual(got["numeric_fields_checked"], 6)
                else:
                    with self.assertRaisesRegex(ValueError, "limits exceeded"):
                        R["check_numeric_widths"](self.root, report)

    def test_initial_independence(self):
        self.assertIn("review.py", R["validate_preflight"]())


if __name__ == "__main__":
    unittest.main(verbosity=2)
