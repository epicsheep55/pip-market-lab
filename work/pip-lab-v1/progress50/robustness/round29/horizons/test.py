import json
from itertools import product
from unittest import TestCase, main

from module import analyze, conflicts


def row(day, hour, sale_day, sale_hour, net="0.01"):
    def at(d, h):
        return f"2026-{d}T{h:02d}:00Z"
    return dict(decision=at(day, hour), symbol="A", entry=at(day, hour + 1),
                exit=at(sale_day, sale_hour), net=net)


def fixture():
    data = {}
    for w, f, m in product(("full", "restart"), ("kucoin", "binance"), ("0", "200")):
        prior = row("07-31", 18, "08-01", 1)
        event = row("08-01", 0, "08-02", 1, "0.010" if m == "0" else "0.0096")
        data[w, f, m] = [prior, event] if w == "full" else [event]
    return data


class EligibleReuse(TestCase):
    def test_decision_boundary_and_counts(self):
        report = json.loads(json.dumps(analyze(fixture())))
        self.assertTrue(report["passed"])
        self.assertEqual((report["checked"], report["fresh"]), (8, 0))
        self.assertEqual((report["all_cells"]["rows"], report["all_cells"]["distinct"],
                          report["all_cells"]["repeated_same_net"]), (12, 2, 9))
        self.assertEqual(report["restart"]["repeated"], 3)
        self.assertEqual(report["restart_only_distinct"], 0)
        self.assertEqual(report["tail_vs_restart"][0]["first"], 1)
        self.assertEqual(report["zero_vs_200"][0]["different_net"], 1)
        self.assertEqual(report["kucoin_vs_binance"][0]["same_net"], 2)

    def test_different_coin_same_time(self):
        data = fixture()
        data["restart", "kucoin", "0"][0]["symbol"] = "B"
        r = analyze(data)
        self.assertFalse(r["passed"])
        self.assertEqual((r["restart_only_distinct"], r["tail_vs_restart"][0]["first_only"]), (1, 1))

    def test_decimal_equality_and_small_difference(self):
        data = fixture()
        data["restart", "kucoin", "0"][0]["net"] = "0.01"
        self.assertTrue(analyze(data)["passed"])
        data["restart", "kucoin", "0"][0]["net"] = "0.010000000001"
        self.assertFalse(analyze(data)["passed"])

    def test_tie_is_blocked_later_decision_is_free(self):
        a = row("08-01", 0, "08-01", 6)
        b = row("08-01", 6, "08-01", 11)
        c = row("08-01", 12, "08-02", 13)
        self.assertEqual(conflicts([c, b, a]),
                         dict(eligible=3, overlapping_pairs=1, same_hour_pairs=1, involved=2))

    def test_all_overlapping_pairs(self):
        rows = [row("08-01", t, "08-02", t + 1) for t in (0, 6, 12)]
        self.assertEqual(conflicts(rows)["overlapping_pairs"], 3)

    def test_duplicate_rejected(self):
        data = fixture()
        data["restart", "binance", "200"] *= 2
        with self.assertRaises(ValueError):
            analyze(data)

    def test_missing_cell(self):
        with self.assertRaises(ValueError):
            analyze({})

    def test_invalid_price_result(self):
        data = fixture()
        data["restart", "binance", "0"][0]["net"] = "NaN"
        with self.assertRaises(ValueError):
            analyze(data)


if __name__ == "__main__":
    main()
