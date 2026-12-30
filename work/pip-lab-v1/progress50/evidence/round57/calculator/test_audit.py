"""Static archives only. No page scripts are executed."""
from pathlib import Path
from runpy import run_path
import unittest


HERE = Path(__file__).resolve().parent
proof = run_path(str(HERE / "audit.py"))["proof"]
road, scan = [(HERE.parent / "archive" / name).read_text(encoding="utf-8")
              for name in ("Roadmap.txt", "ScanReview.txt")]


class History(unittest.TestCase):
    def test_archives(self):
        answer = proof(road, scan)
        self.assertEqual(answer["issues"], [])
        for key, cash, extra, daily, sale, coin, both in (
            ("full", 30, 15, 0, 27, 2, 24), ("restart", 5, 2, 29, 0, 1, 0)
        ):
            row = answer["result"][key]
            names = ("cash", "extra", "control", "no_best", "no_asset")
            self.assertEqual([row["counts"][k] for k in names], [cash, extra, daily, sale, coin])
            self.assertEqual([row["denominators"][k] for k in names], [40, 20, 36, 40, 40])
            self.assertEqual(row["both"], both)

    def test_wrong_case_or_denominator(self):
        for old, new in [
            ('"cash": 30, "control": 0', '"cash": 31, "control": 0'),
            ('"daily_cases": 36', '"daily_cases": 40'),
            ('"control": 29', '"control": 28'),
            ("'extra'?t.cases/2", "'extra'?t.cases"),
            ("?t.daily_cases:t.cases", "?t.cases:t.cases"),
            ('"both": 24', '"both": 23'),
            ('"gain": 34', '"gain": 35'),
        ]:
            with self.subTest(old=old):
                self.assertIn(old, road)
                self.assertTrue(proof(road.replace(old, new, 1), scan)["issues"])

    def test_wrong_scope(self):
        for old, new in [
            ("overlapping cases", "independent cases"),
            ("Five of 40 August–November 2026 restarts", "Five of 40 original cases"),
            ("Separate follow-up.", "One of the ten."),
            ("Compare ten rules", "Compare eleven rules"),
            ("none of 40 stayed above", "one of 40 stayed above"),
        ]:
            with self.subTest(old=old):
                self.assertIn(old, road)
                self.assertTrue(proof(road.replace(old, new), scan)["issues"])
        self.assertTrue(proof(road, scan + "40 restarts")["issues"])

    def test_duplicate_or_truncated_model(self):
        for broken in ("", road.split("const model=")[0], road + "const model={}",
                       road.replace('"daily_cases": 36', '"daily_cases": 1, "daily_cases": 36', 1)):
            self.assertTrue(proof(broken, scan)["issues"])


if __name__ == "__main__":
    unittest.main()
