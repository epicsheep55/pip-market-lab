import json
import sys
import unittest
from decimal import Decimal as D
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def ledger(*records):
    rows, cash = [], D(8)
    for date, gain in records:
        cash += D(gain)
        rows.append(dict(exit=f"2026-{date}T00:00Z", debit="0.5",
                         credit=str(D(".5") + D(gain)), net=gain, settled=str(cash)))
    return rows


def result(rows):
    key = ("daily", "restart", "kucoin", "0")
    return json.loads(json.dumps(analyze({key: rows}), allow_nan=False))["|".join(key)]


class SeparateOmissions(unittest.TestCase):
    def test_sale_only_survives(self):
        x = result(ledger(("08-01", ".10"), ("08-03", ".10"), ("09-01", "-.05")))
        self.assertEqual((D(x["sale_remaining"]), D(x["month_remaining"])), (D("8.05"), D("7.95")))
        self.assertTrue(x["changed"] and x["sale_survives"] and x["same_month"])
        self.assertEqual(x["direction"], "sale_only")

    def test_month_only_survives(self):
        x = result(ledger(("08-01", ".30"), ("08-04", "-.25"), ("09-05", ".12")))
        self.assertEqual((D(x["sale_remaining"]), D(x["month_remaining"])), (D("7.87"), D("8.05")))
        self.assertEqual((x["sale_month"], x["best_month"]), ("2026-08", "2026-09"))
        self.assertTrue(x["changed"] and x["month_survives"])
        self.assertFalse(x["same_month"])
        self.assertEqual(x["direction"], "month_only")

    def test_earliest_ties_and_separate_rebuilds(self):
        x = result(ledger(("08-01", ".10"), ("09-01", ".10"), ("10-01", ".10")))
        self.assertEqual(x["sale_month"], "2026-08")
        self.assertEqual(x["best_month"], "2026-08")
        self.assertEqual((D(x["sale_remaining"]), D(x["month_remaining"])), (D("8.20"),)*2)
        self.assertTrue(x["same_month"])
        self.assertFalse(x["changed"])

    def test_exact_cash_is_not_positive(self):
        x = result(ledger(("08-01", ".10"), ("08-03", ".000000000001")))
        self.assertTrue(x["sale_survives"])
        self.assertFalse(x["month_survives"])
        self.assertEqual(D(x["sale_remaining"]), D("8.000000000001"))
        self.assertEqual(D(x["month_remaining"]), D(8))

    def test_no_positive_month_even_with_positive_sale(self):
        x = result(ledger(("08-01", ".15"), ("08-03", "-.15"), ("09-11", "-.02")))
        self.assertEqual((x["sale_month"], x["best_month"]), ("2026-08", ""))
        self.assertEqual(D(x["month_remaining"]), D("7.98"))
        self.assertFalse(x["changed"] or x["same_month"])

    def test_empty_flat_and_loss(self):
        for rows in ([], ledger(("08-01", "0")), ledger(("08-01", "-.01"))):
            x = result(rows)
            self.assertEqual((x["best_sale"], x["best_month_net"], x["sale_month"], x["best_month"]),
                             ("0", "0", "", ""))
            self.assertFalse(x["same_month"] or x["changed"])
            self.assertEqual(D(x["sale_remaining"]), D(x["month_remaining"]))

    def test_exit_decides_month(self):
        rows = ledger(("09-01", ".12"))
        rows[0].update(entry="2026-08-31T01:00Z", decision="2026-08-31T00:00Z")
        self.assertEqual(result(rows)["best_month"], "2026-09")

    def test_independent_all_keys(self):
        keys = product(("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41"),
                       ("full", "restart"), ("kucoin", "binance"), ("0", "200"))
        cases = {key: ledger(("09-01", ".10" if key[3] == "0" else ".05")) for key in keys}
        out = analyze(cases)
        self.assertEqual(len(out), 64)
        for key in cases:
            self.assertEqual(D(out["|".join(key)]["best_sale"]), D(".10" if key[3] == "0" else ".05"))

    def test_incomplete_or_disagreeing(self):
        for field, value in (("net", "0"), ("settled", "8.20"), ("exit", "2026-12-01T00:00Z"),
                             ("credit", "NaN"), ("debit", "")):
            rows = ledger(("08-01", ".10"))
            rows[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                result(rows)
        with self.assertRaises(ValueError):
            result(ledger(("08-01", ".1"), ("08-01", ".2")))


if __name__ == "__main__":
    unittest.main()
