import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from module import build


def ticket(hour, buy=".54950", sell=".45050", micro="0", duration=25):
    def stamp(offset):
        return (datetime(2026, 8, 1) + timedelta(hours=hour + offset)).strftime("%Y-%m-%dT%H:%MZ")
    fee = D(micro) / 1_000_000
    debit = D(buy) * D("1.001") + fee
    credit = D(sell) * D(".999") - fee
    return dict(feed="kucoin", micro=micro, symbol="XRP", status="ok", decision=stamp(0),
                entry=stamp(1), exit=stamp(duration), reason="time" if duration == 25 else "stop",
                units="1", buy=buy, sell=sell, debit=str(debit), credit=str(credit),
                net=str(credit - debit), gross=str(D(sell) - D(buy)))


class Funding(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(build([])(()), 0)

    def test_equal_cutoff_and_final_loss(self):
        ev = build([ticket(30 * i) for i in range(20)])
        self.assertEqual(ev(tuple(range(18))), -1_800_000_000_000)
        self.assertEqual(ev(tuple(range(19))), -1_900_000_000_000)
        self.assertIsNone(ev(tuple(range(20))))

    def test_one_trillionth_below(self):
        rows = [ticket(30 * i) for i in range(19)]
        rows[0] = ticket(0, buy=".549500500", sell=".450500501")
        ev = build(rows)
        self.assertEqual(ev(tuple(range(18))), -1_800_000_000_001)
        self.assertIsNone(ev(tuple(range(19))))

    def test_no_recovery_after_unfunded(self):
        ev = build([ticket(30 * i) for i in range(19)] + [ticket(570, sell="1.5")])
        self.assertIsNone(ev(tuple(range(20))))
        with self.assertRaises(ValueError):
            ev(tuple(range(20)) + (19,))

    def test_sale_hour_blocked(self):
        ev = build([ticket(0, duration=6), ticket(6), ticket(12)])
        with self.assertRaises(ValueError):
            ev((0, 1))
        self.assertEqual(ev((0, 2)), -200_000_000_000)

    def test_invalid_indices(self):
        ev = build([ticket(0), ticket(30)])
        for path in ((1, 0), (0, 0), (-1,), (2,), (False,), ("0",), [0]):
            with self.subTest(path=path), self.assertRaises(ValueError):
                ev(path)

    def test_two_fixed_charges(self):
        self.assertEqual(build([ticket(0, micro="200")])((0,)), -100_400_000_000)

    def test_principal_floor_and_cap(self):
        self.assertIsInstance(build([ticket(0, buy=".42")])((0,)), int)
        for price in (".41999", ".62"):
            with self.assertRaises(ValueError):
                build([ticket(0, buy=price)])

    def test_bad_record(self):
        for field, value in (("units", "0"), ("buy", "NaN"), ("sell", "Infinity"),
                             ("debit", ".60"), ("credit", ".43"), ("net", ".0000000000001"),
                             ("gross", "-1"), ("net", "0"), ("status", "close"), ("micro", "20"),
                             ("entry", "2026-08-01T02:00Z"), ("exit", ""), ("reason", "stop")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                build([dict(ticket(0), **{field: value})])
        broken = ticket(0)
        del broken["debit"]
        with self.assertRaises(ValueError):
            build([broken])

    def test_mixed_or_unsorted_rows(self):
        for rows in ([ticket(30), ticket(0)], [ticket(0)] * 2,
                     [ticket(0), ticket(30, micro="200")],
                     [ticket(0), dict(ticket(30), feed="binance")]):
            with self.assertRaises(ValueError):
                build(rows)

    def test_precomputed_copy(self):
        original = ticket(0)
        ev = build([original])
        original["net"] = "0"
        self.assertEqual(ev((0,)), -100_000_000_000)

    def test_recorded_single_sales(self):
        # Test every original sale once. No placebo draws or strategy comparisons.
        with (HERE.parents[1] / "round29/Opportunities.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["status"] == "ok"]
        self.assertEqual(len(rows), 1901)
        for feed in ("kucoin", "binance"):
            for micro in ("0", "200"):
                case = [r for r in rows if (r["feed"], r["micro"]) == (feed, micro)]
                evaluate = build(case)
                for i, r in enumerate(case):
                    self.assertEqual(evaluate((i,)), (D(r["credit"]) - D(r["debit"])) * 10**12)


if __name__ == "__main__":
    unittest.main()
