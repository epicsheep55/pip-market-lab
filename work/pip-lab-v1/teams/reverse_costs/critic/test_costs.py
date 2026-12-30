"""Synthetic edge cases and a second arithmetic method for PIP-181."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import review


def up(n, d):
    return (n + d - 1) // d


class CostChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg, cls.evidence = review.load()
        cls.report = review.build()

    def test_preliminary_limit_inclusive_and_neighbor(self):
        for p, limit in ((400_000, 79_207_920), (620_000, 35_643_564)):
            for step, allowed in ((-1, True), (0, True), (1, False)):
                row = review.accounts(self.cfg, limit + step, p)
                self.assertEqual(row["preliminary_fits"], allowed)
                self.assertEqual(row["preliminary"], 800_000 if allowed else 800_001)
                self.assertEqual(row["last_mark_passing_preliminary"], limit)

    def test_two_independent_fee_rounds(self):
        mark = 100_000_001
        fee = up(50_000 * mark, 10**9)
        merged = up(100_000 * mark, 10**9)
        self.assertEqual((fee, merged), (5_001, 10_001))
        boundary = review.ceiling_receipt(620_000, fee)
        self.assertEqual(boundary, 599_002)
        self.assertEqual(589_000 + merged, boundary - 1)
        self.assertLess(599_001 - fee - fee, 589_000)

    def test_exact_95_pass_is_still_loss(self):
        for f in (5_211, 5_264):
            floor = review.ceiling_receipt(620_000, f)
            for extra in (-1, 0, 1):
                y = floor + extra
                self.assertEqual(100 * (y - 2*f) >= 95 * 620_000, extra >= 0)
                self.assertEqual(y - 2*f - 620_000, -31_000 + extra)
            self.assertLess(floor, 599_600)
            self.assertEqual(review.ceiling_receipt(620_001, f), floor + 1)

    def test_strict_stop_equality_is_a_failure(self):
        p, fee, lock = 620_000, 5_006, 76_634
        self.assertEqual(review.margin(p, fee, lock), 0)
        self.assertEqual(review.first_stop_clearance(p, fee, lock), 601_401)
        for delta in (-1, 0, 1):
            self.assertEqual(review.margin(p, fee, lock + delta) > 0, delta < 0)
            gross = 601_400 + delta
            self.assertEqual(100 * (gross - fee) > 85 * (p + fee + lock), delta > 0)

    def test_charge_cap_equality_passes_while_stop_fails(self):
        fee = 5_000
        for extra in (-1, 0, 1):
            p = 620_000 + extra
            locked = 170_000
            self.assertEqual(p + locked + 2 * fee <= 800_000, extra <= 0)
            self.assertLess(review.margin(p, fee, locked, 100), 0)

    def test_separate_deposit_rounding(self):
        mark = 104_220_000
        separate = sum(up(mark * 5080 * size, 10**9) for size in (298, 293))
        single = up(mark * 5080 * (298+293), 10**9)
        self.assertEqual((separate, single), (312_899, 312_898))

    def test_integer_reconstruction_of_all_profiles(self):
        for label in ("opening", "late"):
            period = self.report["results"][label]
            mark = period["mark"]
            fee = up(mark, 20_000)
            for group, p in (("minimum_arithmetic", 400_000), ("request", 620_000)):
                item = period[group]
                self.assertEqual(item["preliminary"], p + up(101 * mark, 20_000))
                self.assertEqual(item["minimum_95_gross"], 19 * p // 20 + fee + fee)
                for setup, sizes in (("existing", ()), ("target", (298,)),
                                     ("bridge", (293,)), ("both", (298, 293))):
                    result = item["profiles"][setup]
                    lock = sum(up(mark * 5080 * s, 10**9) for s in sizes)
                    debit = p + fee + lock
                    self.assertEqual(result["debit"], debit)
                    self.assertEqual(result["funding"], debit + fee)
                    self.assertEqual(result["fits"], debit + fee <= 800_000)
                    self.assertEqual(result["min_gross_strict_stop"], 17 * debit // 20 + 1 + fee)
                    self.assertEqual(result["clears_initial_stop"], 97*p > 85*debit + 100*fee)
                    self.assertEqual(result["clears_at_par"], not sizes)
                    raw = (p * 10**9 + mark * (50_000 + 5080 * sum(sizes)))
                    raw_boundary = (17*raw + mark * 50_000 * 20) // (20 * 10**9) + 1
                    self.assertEqual(result["min_gross_strict_stop_exact"], raw_boundary)

    def test_missing_or_duplicated_row_rejected(self):
        for action in ("drop", "duplicate"):
            example = deepcopy(self.evidence["opening"])
            if action == "drop":
                example["immediate"].pop()
            else:
                example["immediate"][1] = example["immediate"][0]
            with self.assertRaisesRegex(ValueError, "missing or duplicate"):
                review.interval(self.cfg, "opening", example)

    def test_no_account_inherited_after_refusal(self):
        example = deepcopy(self.evidence["opening"])
        next(x for x in example["dated"] if x["rate"] == 5080)["attempts"][1]["bridge_needed"] = False
        with self.assertRaisesRegex(ValueError, "refusal created bridge"):
            review.interval(self.cfg, "opening", example)

    def test_missing_or_changed_sale_rejected(self):
        for field, value in (("receipt", None), ("state", "unknown"), ("receipt", 598_620)):
            example = deepcopy(self.evidence["opening"])
            example["immediate"][0]["unchanged"][field] = value
            with self.assertRaises(ValueError):
                review.interval(self.cfg, "opening", example)
        for bad in (0, None, -1, True, 598_640.0):
            with self.assertRaises(ValueError):
                review.sale_only_bounds(bad)

    def test_sale_only_integer_intervals(self):
        # A rational grid of hypothetical pre-cut values on either side of integer boundaries.
        for y in (1, 397, 596_207, 598_640, 599_422, 599_528):
            lower, upper = review.sale_only_bounds(y)
            possibilities = {n // 397 for n in range(400*y, 400*(y+1))}
            self.assertEqual((lower, upper), (min(possibilities), max(possibilities)))
            self.assertEqual(review.sale_only_bounds(y, 0), (y, y))

    def test_favorable_prices_never_create_evidence(self):
        self.assertEqual(self.report["published_floor_passes"], 0)
        self.assertEqual(self.report["favorable_numeric_passes"], 12)
        self.assertEqual(self.report["least_favorable_margin"], 1_290)
        self.assertEqual(self.report["best_possible_reuse_change"], -27_258)
        self.assertIsNone(self.report["guaranteed_reverse_minimum"])
        for period in self.report["results"].values():
            self.assertFalse(period["minimum_arithmetic"]["preliminary_fits"])
            for control in period["zero_sale_reduction_only"]:
                self.assertLess(control["maximum_reuse_change"], 0)


if __name__ == "__main__":
    review.check(sys.argv[1:] in ([], ["--record"]), "arguments")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(CostChecks)
    tests = [t._testMethodName for t in suite]
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    review.check(result.wasSuccessful() and result.testsRun == len(tests) and not result.skipped,
                 "test failure")
    report = {"tests_passed": result.testsRun, "tests": tests,
              "sha256": {name: sha256((HERE / name).read_bytes()).hexdigest()
                         for name in ("Review.json", "review.py", "test_costs.py", "Inputs.json")}}
    data = (json.dumps(report, indent=2) + "\n").encode()
    path = HERE / "Checks.json"
    if sys.argv[1:]:
        with path.open("xb") as file:
            file.write(data)
    review.check(path.read_bytes() == data, "preserve prior tests and investigate")
