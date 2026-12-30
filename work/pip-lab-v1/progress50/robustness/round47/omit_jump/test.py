import json
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


DATES = ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01")


def ledger(*entries):
    cash, rows = D(8), []
    for date, gain in entries:
        cash += D(gain)
        rows.append(dict(exit=date + "T00:00Z", debit=".50", credit=str(D(".50") + D(gain)),
                         net=str(gain), settled=str(cash)))
    return rows


def run(rows):
    key = ("daily", "full", "kucoin", "0")
    return json.loads(json.dumps(analyze({key: rows}), allow_nan=False))["daily|kucoin|0"]


class Blocks(unittest.TestCase):
    def test_all_81_sign_patterns(self):
        for amounts in product((D("-.10"), D("0"), D(".10")), repeat=4):
            x = run(ledger(*zip(DATES, amounts)))
            deleted = [sum(amounts[:i] + amounts[i+1:]) for i in range(4)]
            self.assertEqual([D(x["residuals"][b]) for b in "ABCD"], deleted)
            self.assertEqual(x["surviving"], sum(n > 0 for n in deleted))
            self.assertEqual(x["positive_blocks"], amounts.count(D(".10")))
            self.assertEqual(x["all_positive"], min(amounts) > 0)
            self.assertEqual(x["mixed_sign"], min(amounts) < 0 < max(amounts))
            best = max(D(0), *amounts)
            self.assertEqual(x["best"], "ABCD"[amounts.index(best)] if best else "")
            self.assertEqual(D(x["best_net"]), best)
            self.assertEqual(D(x["remaining"]), sum(amounts) - best)

    def test_no_positive_does_not_drop_a_loss(self):
        x = run(ledger((DATES[0], "-.1"), (DATES[2], "0")))
        self.assertEqual((x["best"], x["best_net"], D(x["remaining"])), ("", "0", D("-.1")))
        self.assertFalse(x["mixed_sign"])

    def test_verified_empty(self):
        x = run([])
        self.assertEqual((x["best"], x["remaining"], x["surviving"]), ("", "0", 0))
        self.assertEqual(x["residuals"], dict.fromkeys("ABCD", "0"))

    def test_inherited_settlement_and_year_boundary(self):
        rows = ledger(("2025-11-30", ".05"), ("2025-12-01", ".15"),
                      ("2026-01-01", "-.01"), ("2026-03-31", ".03"), ("2026-04-01", ".09"))
        rows[1]["entry"] = "2025-11-30T12:00Z"
        rows[4]["entry"] = "2026-03-31T06:00Z"
        x = run(rows)
        self.assertEqual((x["best"], D(x["best_net"]), D(x["remaining"])), ("B", D(".17"), D(".14")))
        self.assertEqual((x["surviving"], x["positive_blocks"]), (4, 3))

    def test_tiny_net_and_strict_zero(self):
        x = run(ledger((DATES[0], ".10"), (DATES[1], ".000000000001"), (DATES[3], "-.000000000001")))
        self.assertEqual(x["remaining"], "0")
        self.assertEqual(x["surviving"], 3)

    def test_all_36_keys_no_restart_substitution(self):
        keys = product(("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43"),
                       ("full", "restart"), ("kucoin", "binance"), ("0", "200"))
        actual = analyze({key: ledger((DATES[3], ".1" if key[1] == "full" else "-.2")) for key in keys})
        self.assertEqual(len(actual), 36)
        for value in actual.values():
            self.assertEqual((value["best"], D(value["best_net"])), ("D", D(".1")))

    def test_bad_dates_or_cash_withheld(self):
        for field, bad in (("exit", "2026-12-01T00:00Z"), ("exit", "2025-07-31T23:00Z"),
                           ("exit", ""), ("credit", "NaN"), ("net", "0"), ("settled", "8.2")):
            rows = ledger((DATES[1], ".1"))
            rows[0][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                run(rows)
        with self.assertRaises(ValueError):
            run(ledger((DATES[3], ".1"), (DATES[2], ".1")))


if __name__ == "__main__":
    unittest.main()
