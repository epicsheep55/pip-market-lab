"""Only the six supplied Accounts.csv files. Independent exact rational arithmetic."""
import csv
from copy import deepcopy
from fractions import Fraction as Q
from itertools import permutations, product
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from comparison import counts

ROUNDS = (25, 27, 29, 31, 35, 37)
WINDOWS = ("full", "restart")
KEYS = set(product(("kucoin", "binance"), ("0", "200")))
NAMES = ("cash", "passive", "control", "no_best", "no_asset", "sales", "extra")


def read(number):
    assert number in ROUNDS
    path = ROOT.parents[1] / "ideas" / ("round" + str(number)) / "Accounts.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 8 and {r["window"] for r in rows} == set(WINDOWS)
    return {window: [r for r in rows if r["window"] == window] for window in WINDOWS}


def independent(rows):
    assert len(rows) == 4 and {(r["feed"], r["micro"]) for r in rows} == KEYS
    assert len({r["window"] for r in rows}) == 1
    totals = dict.fromkeys(NAMES, 0)
    for r in rows:
        assert r["missing"] == r["unresolved"] == "0" and r["problem"] == ""
        assert Q(r["outstanding_debit"]) == 0 and Q(r["cost"]) >= 0
        # Derive cash independently from gross and expenses rather than trusting the label.
        ending = 8 + Q(r["gross"]) - Q(r["cost"])
        assert ending == Q(r["cash"]) == Q(r["remaining_cash"])
        assert ending >= max(Q(r["no_asset"]), Q(r["no_best"]))
        tests = (ending > 8, ending > Q(r["passive"]), ending > Q(r["control"]),
                 Q(r["no_best"]) > 8, Q(r["no_asset"]) > 8,
                 int(r["sales"]) >= 100, r["micro"] == "200" and ending > 8)
        for key, success in zip(NAMES, tests, strict=True):
            totals[key] += int(success)
    return totals


def dollars(units):
    return f"{units // 10**12}.{units % 10**12:012d}"


def near_ties():
    # Synthetic mutations of the same four records for strict numerical cutoffs.
    data = read(25)["full"]
    for r in data:
        delta, sale_total = {("kucoin","0"): (2,100), ("kucoin","200"): (0,99),
                             ("binance","0"): (-1,99), ("binance","200"): (1,100)}[r["feed"],r["micro"]]
        amount = 8 * 10**12 + delta
        r.update(cash=dollars(amount), remaining_cash=dollars(amount), gross="0.500000000",
                 cost=dollars(500_000_000_000 - delta), passive="8", control="8",
                 no_best=dollars(amount-1), no_asset=dollars(amount-1), no_zec=dollars(amount-1),
                 sales=str(sale_total))
    return data


class AccountComparisonAudit(unittest.TestCase):
    def valid(self, rows, expected):
        snapshot = deepcopy(rows)
        actual = counts(rows)
        self.assertEqual(actual, expected)
        self.assertTrue(all(type(value) is int for value in actual.values()))
        self.assertEqual(rows, snapshot)

    def reject(self, label, rows):
        with self.subTest(case=label), self.assertRaises(ValueError):
            counts(rows)

    def test_accounts_and_order(self):
        total = {w: dict.fromkeys(NAMES, 0) for w in WINDOWS}
        for number in ROUNDS:
            for window, rows in read(number).items():
                expected = independent(rows)
                for key in NAMES:
                    total[window][key] += expected[key]
                with self.subTest(number=number, window=window):
                    for perm in permutations(rows):
                        self.valid(list(perm), expected)
        self.assertEqual([total["full"][k] for k in NAMES], [18,20,0,15,0,20,9])
        self.assertEqual([total["restart"][k] for k in NAMES], [0,0,17,0,0,0,0])

    def test_exact_thresholds(self):
        data = near_ties()
        # Every printed amount rounds to $8.00. Ties never count as gains.
        expected = dict(cash=2, passive=2, control=2, no_best=1, no_asset=1, sales=2, extra=1)
        self.assertEqual(independent(data), expected)
        self.valid(data, expected)
        for r in data:
            r["passive"] = r["cash"]
            r["control"] = r["cash"]
        self.valid(data, dict(expected, passive=0, control=0))

    def test_grouping(self):
        for n in ROUNDS:
            groups = read(n)
            rows = groups["full"]
            self.reject((n, "too few"), rows[:-1])
            self.reject((n, "too many"), rows + rows[:1])
            for i in range(4):
                bad = deepcopy(rows)
                bad[i] = groups["restart"][i]
                self.reject((n,"mixed window",i), bad)
                bad[i] = deepcopy(rows[(i+1)%4])
                self.reject((n,"duplicate key",i), bad)
        rows = read(25)["full"]
        for name, value in (("window","weekly"), ("micro","201"), ("micro","0.0002"),
                            ("micro","0.0"), ("feed","other"), ("micro",200)):
            changed = deepcopy(rows)
            changed[1][name] = value
            self.reject((name,value), changed)
        self.reject("unknown window", [dict(r,window="weekly") for r in rows])

    def test_unresolved_or_inconsistent(self):
        for key, value in (("missing","1"),("unresolved","1"),("problem","unobserved sale"),
                           ("outstanding_debit","0.000000000001"),("remaining_cash","8"),
                           ("gross","1"),("cost","0.0"),("cost","-0.000000000001"),
                           ("no_asset","99"),("no_best","99"),("sales","100.0"),
                           ("sales","-1"),("sales",True),("missing",False)):
            changed = read(27)["full"]
            changed[1][key] = value
            self.reject((key,value), changed)
        for name in ("window","feed","micro","sales","cash","passive","control","no_best",
                     "no_asset","remaining_cash","missing","unresolved","problem","outstanding_debit",
                     "gross","cost","budget"):
            changed = read(25)["full"]
            del changed[0][name]
            self.reject(("omitted",name),changed)

    def test_nonordinary_money(self):
        for name in ("cash", "passive", "control", "no_best", "no_asset", "cost",
                     "gross", "remaining_cash", "outstanding_debit"):
            for bad in (None, False, 8, 8.0, "", "NaN", "-Infinity", "sNaN", "8e0", " 8", "8 ",
                        "8,00", "8_0", "8.0.1"):
                rows = read(31)["full"]
                rows[3][name] = bad
                self.reject((name,repr(bad)), rows)

    def test_expense_floor_even_when_cash_reconciles(self):
        # 99 sales paid both sides. 99 * 2 * 200 millionths = $0.0396 minimum.
        # The tied row still closes at $8 in each mutation, isolating the fee check.
        for value in ("-0.000000001", "0", "0.000000001", "0.039599999"):
            data = near_ties()
            row = next(r for r in data if r["feed"] == "kucoin" and r["micro"] == "200")
            row.update(cost=value, gross=value)
            self.assertEqual(Q(row["cash"]), 8 + Q(row["gross"]) - Q(row["cost"]))
            self.reject(("below_expense_floor", value), data)


if __name__ == "__main__":
    unittest.main()
