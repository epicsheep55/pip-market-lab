"""Synthetic model comparison. No scanner reader, app imports or external calls."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal as D
from itertools import product
from math import floor
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle as ref
from examples import A, B, POOL, independent, many, method, prices, row


class Examples(unittest.TestCase):
    def check_pair(self, a, *rest, horizon=0):
        records = sorted((a, *rest), key=lambda x: (x["at"], x["cycle"]))
        lo, hi = ref.RANGES[horizon]
        predicted = ref.inspect(records, a, lo, hi)
        observed = method.evaluate(prices, records, a, lo, hi)
        self.assertEqual(predicted, observed)
        return observed

    def test_timing(self):
        for idx, (lo, hi) in enumerate(ref.RANGES):
            for t, outcome in ((lo-.001, "absent"), (lo, "paired"), (hi, "paired"), (hi+.001, "absent")):
                q = self.check_pair(row(), row(A+t, mark=1007), horizon=idx)
                self.assertEqual(q["match"], outcome)
                if outcome == "paired":
                    status = "outside" if t == lo else "inside"
                    self.assertEqual(q["chart_time"], status)
                    self.assertEqual(q["sale_time"], status)
            a = row(A + .2)
            q = self.check_pair(a, row(A + .2 + lo, age=0, sale_age=0), horizon=idx)
            self.assertEqual((q["chart_time"], q["sale_time"]), ("inside", "inside"))
            q = self.check_pair(row(), horizon=idx)
            self.assertEqual(q["match"], "absent")
            self.assertEqual(q["quantity"], "unavailable")

    def test_first_qualifier_blocks_replacement(self):
        later = row(A+1100, mark=1150, back=800000)
        for label, a, others in (
            ("tied_anchor", row(clean=False), (row(cycle=22),)),
            ("anchor_history", row(clean=False), ()),
            ("tied_later", row(), (row(A+1000, clean=False), row(A+1000, cycle=3))),
            ("cycle", row(cycle=20), (row(A+1000, cycle=19, clean=False),)),
            ("cycle", row(cycle=20), (row(A+1000, cycle=20),)),
            ("later_history", row(), (row(A+1000, clean=False),)),
        ):
            r = self.check_pair(a, *others, later)
            self.assertEqual(r["match"], label)
            self.assertEqual(r["chart"], "unavailable")
            self.assertEqual(r["none"]["exact"], "unavailable")
        bad = row(A+1000, mark=0, rate=None)
        r = self.check_pair(row(), bad, later)
        self.assertEqual((r["chart"], r["quantity"]), ("invalid", "later_quote"))
        alien = row(A+1100, pool=(*POOL[:-1], "flag"))
        with self.assertRaises(ValueError):
            method.evaluate(prices, [row(), alien], row(), 900, 1800)

    def test_chart(self):
        for value, label in ((999, "below"), (1000, "zero"), (1006.999999, "small"),
                             (1007, "p07"), (1019.999999, "p07"), (1020, "p2"),
                             (1049.999, "p2"), (1050, "p5"), (1099.999, "p5"), (1100, "p10")):
            q = self.check_pair(row(age=90), row(A+1000, age=90, mark=value, back=626001))
            self.assertEqual(q["chart"], label)
            self.assertEqual(q["none"]["gain"], "over" if value >= 1007 else "none")
        for mark in (True, None, -1, 0, float("nan"), float("inf")):
            q = self.check_pair(row(mark=mark), row(A+1000, back=626001))
            self.assertEqual((q["chart"], q["none"]["exact"]), ("invalid", "over"))
        for age in (-.001, 90.001, 1000):
            q = self.check_pair(row(), row(A+1000, age=age, mark=1200))
            self.assertEqual(q["chart"], "age")
        later = row(A+1000)
        later["observed"]["observed_at"] = False
        self.assertEqual(self.check_pair(row(), later)["chart"], "invalid")

    def test_strict_exit_and_gain_gap(self):
        for qty, name in ((99, "partial"), (100, "same"), (101, "more")):
            for units, expected in ((626000, "low"), (626001, "over")):
                r = self.check_pair(row(), row(A+1000, qty=qty, mark=1007, back=units, principal=420000))
                self.assertEqual(r["quantity"], name)
                self.assertEqual(r["none"]["cash"], "unavailable" if qty > 100 else expected)
                self.assertEqual(r["none"]["gain"], expected if qty == 100 else "unmatched")
                self.assertEqual(r["target"]["cash"], "unavailable" if qty > 100 else "low")
        # Keeping the residue unpriced means 99% of the lot still pays 100% of the basis.
        q = self.check_pair(row(), row(A+1000, qty=1, mark=1100, back=626001))
        self.assertEqual((q["none"]["eligible"], q["none"]["exact"]), ("over", "unavailable"))
        self.assertEqual(self.check_pair(row(), row(A+1000, back=672041))["target"]["cash"], "low")
        self.assertEqual(self.check_pair(row(), row(A+1000, back=672042))["target"]["cash"], "over")

    def test_declared_precision_and_malformed_quotes(self):
        for x, y in ((None, 6), (6, None), (None, None)):
            q = self.check_pair(row(decimals=x), row(A+1000, decimals=y, mark=1120, back=790000))
            self.assertEqual((q["decimals"], q["none"]["gain"]), ("missing", "unmatched"))
        self.assertEqual(self.check_pair(row(), row(A+1000, decimals=8))["quantity"], "scale")
        self.assertEqual(self.check_pair(row(), row(A+1000, decimals=0))["quantity"], "scale")
        self.assertEqual(self.check_pair(row(decimals=0), row(A+1000, decimals=0))["quantity"], "same")
        unexpected = row(A+1000)
        unexpected["lot"]["buy"] = D(A)
        self.assertEqual(self.check_pair(row(), unexpected)["quantity"], "unordered")
        for patch in (dict(rate=None), dict(raw_patch={"amount": .620001}),
                      dict(evidence_patch={"quote_full": False}), dict(decimals=True),
                      dict(evidence_patch={"impact_pct": 1.00001}),
                      dict(evidence_patch={"return_quote_raw": 2**64}),
                      dict(evidence_patch={"quote_pool": "other"}), dict(rate=.994)):
            for left in (False, True):
                q = self.check_pair(row(**patch) if left else row(),
                                    row(A+1000, mark=1040, **({} if left else patch)))
                self.assertEqual(q["quantity"], "anchor_quote" if left else "later_quote")
                self.assertEqual(q["none"]["gain"], "unmatched")

    def test_opening_limits(self):
        counterparty = row(A+1300, back=900000, mark=1100)
        cases = (
            # input, fee, immediate return, scenario, expected admission
            (419999, 3000, 900000, "none", "outside"),
            (820001, 3000, 900000, "none", "outside"),
            (820000, 3000, 900000, "none", "different"),
            (420000, 3000, 900000, "both", "ceiling"),
            (620000, 3000, 595000, "none", "screen"),
            (620000, 3000, 594999, "none", "return"),
            (620000, 3000.01, 595000, "none", "return"),
            (700000, 3010.5, 678172, "both", "stop"),
            (700000, 3010.5, 678173, "both", "screen"),
            (700070, 3994.5, 900000, "both", "ceiling"),
            (700070, 3994.49, 900000, "both", "screen"),
            (700000, 28690.5, 900000, "both", "ceiling"),
            (700000, 28690.51, 900000, "both", "cost"),
        )
        for cost, fee, back, case, expected in cases:
            r = self.check_pair(row(principal=cost, fee=fee, back=back), counterparty)
            self.assertEqual(r[case]["input"], expected)
            self.assertEqual(r[case]["gain"], "over" if expected == "screen" else "unmatched")
        for rate in (.9995, 1.0005):
            q = self.check_pair(row(rate=rate), counterparty)
            self.assertEqual(q["none"]["input"], "different")
        # A larger future fee may erase the margin without changing the initial test.
        q = self.check_pair(row(back=595000), row(A+1000, fee=7000, back=630000))
        self.assertEqual((q["none"]["input"], q["none"]["cash"]), ("screen", "low"))

    def test_fraction_grid(self):
        for principal, entry_rate, sale_rate, fee, case in product(
                (420000, 620000, 700000, 725690, 725691, 820000),
                (.995, .9995, 1, 1.0005, 1.005), (.995, 1, 1.005),
                (2500, 3000.01, 8867.5), ref.CASES):
            a = row(principal=principal, rate=entry_rate, fee=fee, back=principal)
            basis = principal * max(1, ref.rat(entry_rate)) + ref.RENT[case]
            threshold = (basis + max(3000, ref.rat(fee)) + 3100) / min(1, ref.rat(sale_rate))
            for back in (floor(threshold), floor(threshold)+1):
                result = self.check_pair(a, row(A+950, rate=sale_rate, back=back, fee=3100, mark=1007))
                self.assertEqual(result[case]["cash"], "over" if back > threshold else "low")

    def test_repeats_shared_endpoints_and_tail(self):
        v = many()
        audit = Counter(duplicate=3, other_roster=2)
        result = method.summary(prices, v, A, B, audit)
        self.assertEqual(result, independent(v, audit=audit))
        self.assertEqual(tuple(result[k] for k in ("entries", "retained", "approvals", "pools")), (9, 13, 4, 2))
        self.assertEqual([result["quarter"][k] for k in ("distinct", "endpoints", "largest")], [1, 2, 2])
        self.assertEqual(result["quarter"]["all"]["match"], {"paired": 3, "later_history": 1})
        self.assertEqual(result["later"]["repeat"]["quantity"], {"partial": 1, "later_quote": 1})
        reset = {p: [q for q in rows if q["at"] >= B] for p, rows in v.items()}
        self.assertEqual(method.summary(prices, reset, B, B+10800, {}), independent(reset, B, B+10800))
        self.assertEqual(independent(reset, B, B+10800)["pools"], 2)
        self.assertEqual(method.summary(prices, {}, A, B, {}), independent({}))
        different = deepcopy(result)
        merged = method.plus(result, different)
        self.assertEqual(merged["quarter"]["largest"], 2)
        self.assertEqual(merged["quarter"]["endpoints"], 4)
        self.assertEqual(merged["pools"], 4)
        self.assertEqual(result, different)


if __name__ == "__main__":
    unittest.main(verbosity=2)
