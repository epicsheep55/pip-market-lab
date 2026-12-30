import json
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def sale(day, value, charge="0", symbol="ZEC", units="1", end="01", **edits):
    cost = D(charge) / 1_000_000
    debit = D(".50") + cost
    credit = D(".50") + D(value) - cost
    r = dict(symbol=symbol, decision=f"2026-08-{day:02}T00:00Z",
             entry=f"2026-08-{day:02}T01:00Z", exit=f"2026-08-{day+1:02}T{end}:00Z",
             reason="time", units=units, buy=".49", sell=".51", debit=str(debit),
             credit=str(credit), net=str(credit-debit), gross=str(D(value)+D(".003")),
             settled="8.0", cap="0.62")
    return dict(r, **edits)


def cases():
    return {("daily", w, "kucoin", m): [] for w, m in product(("full", "restart"), ("0", "200"))}


class Dependence(unittest.TestCase):
    def test_repeated_wins_and_strict_flips(self):
        data = cases()
        for (_, window, _, m), rows in data.items():
            rows.extend([sale(1, ".0002", m), sale(3, ".004", m, symbol="SOL"),
                         sale(5, "-.001", m), sale(7, ".0004", m)])
            if window == "restart":
                for r in rows:
                    r.update(settled="8.10", cap="0.61")
        x = json.loads(json.dumps(analyze(data), allow_nan=False))
        self.assertEqual((x["restart_rows"], x["restart_exact"]), (8, 8))
        self.assertEqual((x["restart_wins"], x["restart_wins_exact"]), (4, 4))
        self.assertEqual((x["fee_pairs"], x["fee_both_positive"], x["fee_flips"]), (8, 2, 2))
        self.assertEqual((x["fee_win_changes"], x["fee_zero_transitions"]), (4, 2))
        self.assertEqual((x["zec"]["fee_pairs"], x["zec"]["fee_both_positive"]), (6, 0))
        self.assertEqual(x["restarts"]["daily|restart|kucoin|0"]["restart_wins"], 3)
        self.assertEqual(x["fees"]["daily|full|kucoin"]["fee_flips"], 1)

    def test_changed_quantity_and_reverse_flip(self):
        data = cases()
        data["daily", "full", "kucoin", "0"].append(sale(1, "-.0003"))
        data["daily", "full", "kucoin", "200"].append(sale(1, ".0007", "200", units=".99"))
        data["daily", "restart", "kucoin", "0"].append(sale(1, ".0008", units=".98"))
        x = analyze(data)
        self.assertEqual((x["restart_endpoints"], x["restart_exact"], x["restart_flips"]), (1, 0, 1))
        self.assertEqual((x["fee_pairs"], x["fee_same_terms"], x["fee_negative_to_positive"]), (1, 0, 1))
        self.assertEqual(x["fee_flips_same_terms"], 0)

    def test_changed_exit_or_symbol_unpaired(self):
        data = cases()
        data["daily", "full", "kucoin", "0"].append(sale(1, ".01"))
        data["daily", "full", "kucoin", "200"].append(sale(1, ".01", "200", end="02"))
        data["daily", "restart", "kucoin", "0"].append(sale(1, ".01", symbol="ETH"))
        x = analyze(data)
        self.assertEqual((x["restart_endpoints"], x["restart_only"]), (0, 1))
        self.assertEqual((x["fee_pairs"], x["fee_base_only"], x["fee_extra_only"]), (0, 2, 1))

    def test_endpoint_won_but_not_identical(self):
        data = cases()
        data["daily", "full", "kucoin", "0"].append(sale(1, ".020"))
        data["daily", "restart", "kucoin", "0"].append(sale(1, ".020", sell=".512"))
        x = analyze(data)
        self.assertEqual((x["restart_wins_endpoint"], x["restart_wins_repeated"], x["restart_wins_exact"]), (1, 1, 0))

    def test_separate_36_pairs(self):
        keys = product(("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43"),
                       ("full", "restart"), ("kucoin", "binance"), ("0", "200"))
        x = analyze({key: [sale(1, ".01", key[-1])] for key in keys})
        self.assertEqual((x["restart_groups"], x["fee_groups"]), (36, 36))
        self.assertEqual((x["restart_wins_exact"], x["fee_both_positive"]), (36, 36))
        self.assertEqual((len(x["restarts"]), len(x["fees"])), (36, 36))

    def test_missing_duplicate_and_bad_charge(self):
        key = ("daily", "full", "kucoin", "0")
        for rows in ([sale(1, ".01")] * 2, [sale(1, ".01", net="0")], [sale(1, ".01", buy="NaN")]):
            with self.assertRaises(ValueError):
                analyze({**cases(), key: rows})
        bad = cases()
        bad[key] = [sale(1, ".01")]
        bad[key[:-1] + ("200",)] = [sale(1, ".01")]
        with self.assertRaises(ValueError):
            analyze(bad)
        del bad[key]
        with self.assertRaises(ValueError):
            analyze(bad)


if __name__ == "__main__":
    unittest.main()
