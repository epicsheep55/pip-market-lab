"""Independent decimal evaluation of the static admission inequalities and the 36-case matrix."""
from decimal import Decimal as D, ROUND_CEILING
from fractions import Fraction
import importlib.util
import itertools
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("admission_bounds", Path(__file__).with_name("bounds.py"))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

S = D("105.28") / D(10**9)
MICRO = D(10**6)


def decimal_stop(p, entry_fee, rent):
    debit = D(p) / MICRO
    cost = debit + (entry_fee + rent) * S
    net = min(debit, debit * D(".97"), debit) - S * 50000
    return net > cost * D(".85")


def decimal_return(p, fee, amount):
    return D(amount) / MICRO - (fee + 50000) * S >= D(p) / MICRO * D(".95")


def charge(lamports):
    return int((S * lamports * MICRO).to_integral_value(rounding=ROUND_CEILING))


class TestAdmission(unittest.TestCase):
    def test_scenario_grid(self):
        for p, case, accounts, size in itertools.product((420000,620000), b.CASES, b.ACCOUNTS, (165,170)):
            r = b.row(p, case, accounts, size)
            fee = 100000 if case == "stress" else 50000
            target = (754475 if size == 165 else 767350) if accounts != "reuse" else 0
            bridge = 754475 if accounts == "target_bridge" else 0
            rent = target + bridge
            self.assertEqual(r["trial_budget"], p + charge(fee)*2 + charge(target) + charge(bridge))
            self.assertEqual(r["entry_cost_exact"], Fraction(D(p) + (fee+rent)*S*MICRO))
            self.assertEqual(r["hard_stop_permits"], decimal_stop(p, fee, rent))
            self.assertEqual(r["hard_stop_permits"], accounts == "reuse")
            self.assertEqual(r["entry_fee_allowed"], fee == 50000)
            self.assertFalse(r["initial_reserve_fits"])
            first = r["min_principal_stop"]
            self.assertTrue(decimal_stop(first, fee, rent))
            self.assertFalse(decimal_stop(first-1, fee, rent))
            last = r["max_principal_budget"]
            self.assertLessEqual(D(last)/MICRO + (fee+rent)*S, D(".8"))
            self.assertGreater(D(last+1)/MICRO + (fee+rent)*S, D(".8"))
            threshold = r["reverse_required"]
            self.assertTrue(decimal_return(p, fee, threshold))
            self.assertFalse(decimal_return(p, fee, threshold-1))
            last_fee = r["max_entry_fee_lamports"]
            if last_fee:
                self.assertTrue(decimal_stop(p, last_fee, rent))
            if last_fee < 50000:
                self.assertFalse(decimal_stop(p, last_fee+1, rent))
            last_rent = r["max_deposit_lamports"]
            self.assertTrue(decimal_stop(p, fee, last_rent))
            self.assertFalse(decimal_stop(p, fee, last_rent+1))
            keep = {"reference":D(1), "standard":D(".9925"), "stress":D(".985")}[case]
            lamports = int(D(p)/MICRO * keep / S)
            self.assertEqual(r["flat_cost_only_return"], int(lamports * S * MICRO * keep))
            self.assertEqual(r["clears_reverse_bound"], case != "stress")
            self.assertTrue(r["entry_cost_fits"])

    def test_strict_boundary(self):
        # The 97%-less-sale-fee cap equals exactly 85% of cost in this artificial example.
        self.assertEqual(D(454020)*D(".97") - 50000*S*MICRO,
                         D(".85")*(D(454020)+550000*S*MICRO))
        for delta in (-1,0,1):
            self.assertEqual(b.stop_upper(454020+delta,50000,500000), delta == 1)
        for p, expected in ((420000,409528),(620000,599528)):
            self.assertTrue(decimal_return(p, 50000, expected))
            self.assertEqual(b.reverse_required(p, 50000), expected)
            self.assertEqual(b.row(p,"standard","reuse",165)["quote_screen_required"], expected+72)

    def test_reserve(self):
        for minimum, cap, threshold in ((420000,800000,7600), (400000,800000,8000),
                                        (500000,1000000,10000)):
            limit = Fraction(threshold,101)
            self.assertTrue(b.reserve(minimum, cap, limit)["fits"])
            self.assertFalse(b.reserve(minimum, cap, limit+Fraction(1,10**10))["fits"])
            self.assertFalse(b.reserve(minimum, cap, b.BUY)["fits"])
        self.assertEqual(b.reserve(420000,800000,b.BUY)["required"], 951664)
        self.assertEqual(b.reserve(420000,800000,b.BUY)["max_principal"], 268336)

    def test_capital_sensitivity(self):
        # Exact proof in the report covers sub-cent initial principal as well.
        for cents in range(1,1001):
            lower = -(-cents//20) * 10000
            upper = (cents//10) * 10000
            self.assertLessEqual(upper-lower, 500000)
            if lower <= upper:
                self.assertFalse(b.reserve(lower,upper,b.BUY)["fits"])

    def test_fee_sensitivity(self):
        for size, maximum in ((165,18097), (170,5222)):
            self.assertEqual(b.row(620000,"reference","target",size)["max_entry_fee_lamports"], maximum)
            self.assertFalse(decimal_stop(420000, 1, b.RENT[size]))
            self.assertFalse(decimal_stop(620000, 1, b.RENT[size] + b.RENT[165]))
            self.assertTrue(decimal_stop(620000, maximum, b.RENT[size]))
            self.assertFalse(decimal_stop(620000, maximum+1, b.RENT[size]))

    def test_originals_and_changes(self):
        reports = b.make_reports()
        for name, content in reports.items():
            self.assertEqual(content, (b.HERE / name).read_bytes())
        data = b.inputs()
        rows = [b.row(*args) for args in itertools.product(b.TICKETS, b.CASES, b.ACCOUNTS, b.RENT)]
        self.assertEqual(b.reconcile(data, rows), 18)
        data["scenarios"][0]["coverage"]["budget_fits"] -= 1
        with self.assertRaises(ValueError):
            b.reconcile(data, rows)


if __name__ == "__main__":
    unittest.main()
