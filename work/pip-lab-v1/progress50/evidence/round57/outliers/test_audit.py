"""Archived text and sealed summaries only."""
import hashlib
import json
from pathlib import Path
from runpy import run_path
import unittest

audit = run_path(str(Path(__file__).with_name("audit.py")))
ARCHIVE = Path(__file__).resolve().parents[1]/"archive"


def archived(name,expected):
    raw = (ARCHIVE/name).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError("Changed page archive")
    return raw.decode()


class Sample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.road = archived("Roadmap.txt","648852dd22d3b25ebfc9d33c4d6da84d62b25322daaa54a60e539ff2eb3e9b7f")
        cls.scan = archived("ScanReview.txt","3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28")
        cls.report = audit["proof"](cls.road,cls.scan)

    def test_reason_partition(self):
        r = self.report["result"]
        self.assertEqual((r["reviews_50"],r["safety_50"],r["missing_recent_sale_50"],r["buy_impact_50"]),(19,15,1,3))
        self.assertEqual((r["sale_impact_50"],r["skipped_sale_50"],r["usable_50"]),(0,3,0))
        self.assertEqual(r["both_risk_50"],0)

    def test_population_boundaries(self):
        r = self.report["result"]
        self.assertEqual((r["all_reviews"],r["all_preliminary"]),(60,8))
        self.assertEqual((r["matched_50"],r["markets_50"],r["repeats_50"]),(19,6,13))
        self.assertEqual((r["preliminary_50"],r["preliminary_markets_50"]),(3,2))

    def test_suggested_clarity_fixes(self):
        self.assertEqual(len(self.report["issues"]),2)
        self.assertIn("19 checks",self.report["issues"][0])
        self.assertIn("recent market sale",self.report["issues"][1])
        self.assertEqual(json.loads(json.dumps(self.report)),self.report)

    def test_detect_bad_all_size_count(self):
        revised = self.road.replace("8 of 60 passed Migration","9 of 60 passed Migration")
        self.assertEqual(len(audit["proof"](revised,self.scan)["issues"]),3)

    def test_does_not_depend_on_scan_payload(self):
        stripped = "\n".join(line for line in self.scan.splitlines() if "const packet=" not in line)
        self.assertEqual(audit["proof"](self.road,stripped),self.report)


if __name__=="__main__":
    unittest.main()
