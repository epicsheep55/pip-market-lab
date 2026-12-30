"""Read-only tests. Changed inputs stay in memory."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


audit = run_path(str(Path(__file__).with_name("audit.py")))


class ReplayTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blobs = audit["_load"]()
        cls.reader = audit["_verify"](cls.blobs)
        cls.data = [cls.reader["decode"](cls.blobs[audit[k]]) for k in ("ROWS", "RESULT", "COUNTS", "AGREEMENT")]

    def setUp(self):
        self.rows, self.result, self.counts, self.agreement = deepcopy(self.data)

    def compare(self):
        return audit["_compare"](self.rows, self.data[1], self.result, self.counts, self.agreement)

    def test_exact_prior_replay(self):
        report = audit["proof"]()
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(report["rows"], 179)
        self.assertTrue(report["replay_exact"] and report["nonclock_exact"] and report["coverage_ok"])
        self.assertEqual((report["first"], report["qualified"], report["verified_trades"]), (None, 0, 0))
        self.assertIs(report["live_authority"], False)
        gaps = report["clock"]
        self.assertEqual(gaps["absolute_difference_seconds"], dict(
            start_gap_s="0.000000014868164", end_gap_s="0.00000003647461", max_gap_s="0.00000000904846"))
        self.assertLess(Decimal(gaps["max_difference_seconds"]), Decimal(gaps["tolerance_seconds"]))

    def test_changed_bytes_fail_before_replay(self):
        for name in self.blobs:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "changed file"):
                audit["_verify"](self.blobs | {name: self.blobs[name]+b" "})

    def test_unlinked_projection(self):
        self.agreement["independent"] = "0"*64
        with self.assertRaisesRegex(ValueError, "agreement pin"):
            self.compare()
        self.agreement = deepcopy(self.data[3])
        self.counts["attempt"] = "0"*64
        with self.assertRaisesRegex(ValueError, "projection references"):
            self.compare()

    def test_replayed_or_reported_mismatch(self):
        self.result["all"]["rows"] -= 1
        with self.assertRaisesRegex(ValueError, "second replay"):
            self.compare()
        self.result = deepcopy(self.data[1])
        self.counts["study"]["first_50"] = 0  # False and 0 must stay distinct.
        with self.assertRaisesRegex(ValueError, "non-clock"):
            self.compare()

    def test_clock_changes_are_not_silently_rounded(self):
        self.counts["study"]["coverage"]["max_gap_s"] += 0.000000001
        with self.assertRaisesRegex(ValueError, "primary clock"):
            self.compare()
        self.counts = deepcopy(self.data[2])
        self.counts["study"]["coverage"]["ok"] = False
        with self.assertRaisesRegex(ValueError, "coverage status"):
            self.compare()

    def test_second_reader_rejects_order_and_time_violations(self):
        self.rows[1]["i"] = self.rows[0]["i"]
        with self.assertRaisesRegex(ValueError, "original order"):
            self.reader["calculate"](self.rows)
        self.rows = deepcopy(self.data[0])
        self.rows[-1]["at"] = audit["END"]
        with self.assertRaisesRegex(ValueError, "outside fixed window"):
            self.reader["calculate"](self.rows)

    def test_clock_edges(self):
        start = audit["START"]
        rows = [{"at": start+s} for s in (90, *range(210, 1710, 120), 1710)]
        gaps = dict(ok=True, start_gap_s=90, end_gap_s=90, max_gap_s=120)
        second = {k: (v if k == "ok" else float(v)) for k, v in gaps.items()}
        audit["_clock"](rows, gaps, second)
        for position, delta in ((0, 1), (1, 1), (-1, -1)):
            changed = deepcopy(rows)
            changed[position]["at"] += delta
            with self.subTest(position=position), self.assertRaisesRegex(ValueError, "coverage failed"):
                audit["_clock"](changed, gaps, second)


if __name__ == "__main__":
    main()
