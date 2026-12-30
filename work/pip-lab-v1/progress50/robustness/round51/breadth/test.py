"""Synthetic event-identity and exact daily-net tests, plus sealed confirmation."""
import csv
from decimal import Decimal
import hashlib
import io
from itertools import product
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from module import analyze


def lot(coin="XRP", day=19, hour=1, net=".01", end="2026-08-20T01:00Z"):
    return dict(entry=f"2026-08-{day:02d}T{hour:02d}:00Z", exit=end, symbol=coin,
                net=net, credit=str(Decimal(".50")+Decimal(net)), debit=".50")


def fixture():
    return {k: [lot()] for k in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}


class SharedWins(unittest.TestCase):
    def test_fee_repeats_count_once_per_window(self):
        out = json.loads(json.dumps(analyze(fixture())))
        self.assertEqual(len(out), 6)
        self.assertTrue(all(all(v == 1 for v in d.values()) for d in out.values()))

    def test_same_timestamp_different_coin(self):
        cases = fixture()
        cases["restart", "binance", "0"] = [lot("BNB")]
        out = analyze(cases)
        self.assertEqual(out["restart|all"], dict(union_n=1, common_n=1, win_dates=1,
                                                  win_entries=0, win_exits=0))
        self.assertEqual(out["restart|200"]["win_exits"], 1)

    def test_different_entry_hour(self):
        cases = fixture()
        cases["full", "binance", "0"] = [lot(hour=7)]
        out = analyze(cases)["full|all"]
        self.assertEqual((out["win_dates"], out["win_entries"]), (1, 0))

    def test_different_exit(self):
        cases = fixture()
        cases["full", "kucoin", "200"] = [lot(end="2026-08-19T08:00Z")]
        out = analyze(cases)["full|all"]
        self.assertEqual((out["win_dates"], out["win_entries"], out["win_exits"]), (1, 1, 0))

    def test_one_zero_net_day_still_has_winning_purchase(self):
        cases = fixture()
        cases["full", "kucoin", "200"] = [lot(end="2026-08-19T08:00Z"), lot(hour=13, net="-.01")]
        out = analyze(cases)["full|all"]
        self.assertEqual((out["win_dates"], out["win_entries"]), (0, 1))

    def test_common_exits_do_not_create_common_entry_dates(self):
        cases = fixture()
        cases["full", "kucoin", "200"] = [lot(day=18)]
        out = analyze(cases)["full|all"]
        self.assertEqual((out["union_n"], out["common_n"], out["win_dates"]), (2, 0, 0))

    def test_loss_on_one_charge_cannot_be_pooled(self):
        cases = fixture()
        cases["full", "kucoin", "200"] = [lot(net="-.001")]
        out = analyze(cases)
        self.assertEqual(out["full|0"]["win_exits"], 1)
        self.assertEqual((out["full|all"]["win_dates"], out["full|all"]["win_exits"]), (0, 0))

    def test_empty_account(self):
        cases = fixture()
        cases["full", "kucoin", "200"] = []
        out = analyze(cases)["full|all"]
        self.assertEqual((out["union_n"], out["common_n"]), (1, 0))

    def test_duplicate_identity(self):
        cases = fixture()
        cases["restart", "binance", "200"].append(lot())
        with self.assertRaises(ValueError):
            analyze(cases)

    def test_missing_account(self):
        cases = fixture()
        cases.popitem()
        with self.assertRaises(ValueError):
            analyze(cases)

    def test_sealed_cases(self):
        raw = (HERE.parents[2] / "ideas/round47/Sales.csv").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7")
        cases = {}
        for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
            cases.setdefault((row["window"], row["feed"], row["micro"]), []).append(row)
        out = analyze(cases)
        for fee in ("0", "200", "all"):
            self.assertEqual(out["full|"+fee], dict(union_n=171, common_n=120,
                                                    win_dates=57, win_entries=45, win_exits=45))
            self.assertEqual(out["restart|"+fee], dict(union_n=29, common_n=19,
                                                       win_dates=10, win_entries=7, win_exits=7))


if __name__ == "__main__":
    unittest.main()
