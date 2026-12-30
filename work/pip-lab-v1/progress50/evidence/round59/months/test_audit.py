"""Invented examples only. Run with Python 3.12 -B -I -S."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

here = Path(__file__).resolve().parent
example = run_path(str(here.parent / "fiction.py"))["example"]
valid = run_path(str(here / "audit.py"))["valid"]


class PairTiming(unittest.TestCase):
    def test_exact_request_boundaries_and_no_mutation(self):
        case = example()
        saved = deepcopy(case)
        self.assertIs(valid(case), True)  # 12-second spacing, 60-second buy age
        self.assertEqual(case, saved)

    def test_quote_can_predate_the_selected_scan(self):
        case = example()
        case["market"]["rows"][1]["scan"] = case["pair"]["sale"]["received"]
        self.assertIs(valid(case), True)
        case["market"]["rows"][1]["scan"] -= 0.001
        self.assertIs(valid(case), False)

    def test_review_must_follow_selected_scan(self):
        case = example()
        case["review"] = 999
        self.assertIs(valid(case), False)

    def test_delayed_receipt_cannot_refresh_quote(self):
        case = example()
        case["pair"]["buy"]["received"] = 951
        case["review"] = 1000.001
        self.assertIs(valid(case), False)

    def test_request_spacing_not_receipt_spacing(self):
        case = example()
        case["pair"]["buy"]["received"] = 951
        case["pair"]["sale"]["request"] = 952.00001
        self.assertIs(valid(case), False)
        case["pair"]["sale"].update(request=952, received=999)
        self.assertIs(valid(case), True)

    def test_inverted_requests_or_receipts(self):
        for side, field, stamp in (("buy", "received", 939), ("buy", "received", 952.1),
                                   ("sale", "request", 940.9), ("sale", "received", 951.99),
                                   ("sale", "received", 1001), ("buy", "request", -1)):
            case = example()
            case["pair"][side][field] = stamp
            with self.subTest(side=side, field=field, stamp=stamp):
                self.assertIs(valid(case), False)
        case = example()
        case["pair"]["buy"]["received"] = 952
        self.assertIs(valid(case), True)

    def test_each_quote_must_remain_unexpired(self):
        for side in ("buy", "sale"):
            for expiry, expected in ((None, True), (1000.001, True), (1000, False), (999, False)):
                case = example()
                case["market"]["rows"][1]["scan"] = 980
                case["pair"][side]["expiry"] = expiry
                with self.subTest(side=side, expiry=expiry):
                    self.assertIs(valid(case), expected)

    def test_each_clock_rejects_missing_or_malformed(self):
        for bad in (True, False, 0, -1, "940", {}, float("nan"), float("inf")):
            case = example()
            fields = [(case, "review"), (case["market"]["rows"][1], "scan")]
            fields += [(case["pair"][side], key) for side in ("buy", "sale")
                       for key in ("request", "received", "expiry")]
            for record, key in fields:
                with self.subTest(key=key, bad=bad):
                    original = record.pop(key)
                    self.assertIs(valid(case), False)
                    record[key] = bad
                    self.assertIs(valid(case), False)
                    record[key] = original

    def test_missing_leg_wrong_scan_or_nonfictional(self):
        for key, value in (("buy", None), ("sale", None), ("scan_i", True), ("scan_i", 0)):
            case = example()
            case["pair"][key] = value
            self.assertIs(valid(case), False)
        for index in (True, -1, 4):
            case = example()
            case["market"]["selected"] = index
            self.assertIs(valid(case), False)
        self.assertIs(valid(dict(example(), mode="unsupported")), False)
        self.assertIs(valid(None), False)


if __name__ == "__main__":
    unittest.main()
