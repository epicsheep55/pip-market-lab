import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
import io
from itertools import product
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze, _compare, _index, _repeats


def sale(day, coin, net, stop=False, month=8, **changes):
    d = datetime(2026, month, day)
    stamp = lambda h: (d + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")
    r = dict(decision=stamp(0), entry=stamp(1), exit=stamp(12 if stop else 73),
             symbol=coin, reason="stop" if stop else "time", buy=".49", sell=".5",
             gross=str(D(net)+D(".002")), net=net, units="1", cap=".62",
             debit=".5", credit=str(D(".5")+D(net)))
    return dict(r, **changes)


def case(*sales):
    cash = D(8)
    rows = []
    for r in sales:
        cash += D(r["net"])
        rows.append(dict(r, settled=str(cash)))
    return dict(reviews=[], sales=rows, cash=str(cash))


def cases():
    feeds = ("kucoin", "binance")
    keys = product(("full", "restart"), feeds, feeds, ("0", "200"))
    return {key: case() for key in keys}


class Repeats(unittest.TestCase):
    def test_positive_and_negative_contributions(self):
        data = cases()
        data["restart","kucoin","kucoin","0"] = case(
            sale(1, "SOL", ".01"), sale(5, "ETH", ".02"), sale(11, "XRP", "-.1", True))
        data["restart","binance","binance","0"] = case(
            sale(1, "SOL", "-.01"), sale(5, "ZEC", ".03"), sale(11, "XRP", ".07"),
            sale(16, "SOL", "-.02"))
        x = json.loads(json.dumps(analyze(data)))["diagonal"]["restart|0"]
        self.assertEqual((x["matched"], x["kk_only"], x["bb_only"]), (2, 1, 2))
        self.assertEqual(D(x["matched_delta"]), D("-.15"))
        self.assertEqual(D(x["unmatched_delta"]), D(".01"))
        self.assertEqual(D(x["delta"]), D("-.14"))
        self.assertEqual(D(x["stop_delta"]), D("-.1"))
        self.assertEqual(D(x["by_coin"]["SOL"]), D(".04"))
        self.assertEqual((x["ranked"][0]["symbol"], D(x["ranked"][0]["delta"])), ("XRP", D("-.17")))
        self.assertEqual(sum(D(r["delta"]) for r in x["ranked"]), D(x["delta"]))

    def test_repeats_and_account_balances(self):
        data = cases()
        shared = sale(1, "SOL", ".01")
        data["full","kucoin","binance","200"] = case(
            sale(1, "ETH", ".05", month=7), shared, sale(5, "XRP", ".02"),
            sale(9, "XRP", ".03"), sale(16, "ETH", ".01"))
        data["restart","kucoin","binance","200"] = case(
            dict(shared, units="1.000"), sale(5, "XRP", ".02", units=".99"),
            sale(9, "XRP", "-.03", True), sale(16, "SOL", ".01"))
        x = analyze(data)["repeats"]["kucoin|binance|200"]
        self.assertEqual((x["sales"], x["exact"], x["changed"], x["matched"]), (4, 1, 3, 3))
        self.assertEqual((x["changed_terms"], x["restart_only"], x["full_only"]), (2, 1, 1))
        self.assertEqual((x["different_units"], x["different_exit"]), (1, 1))

    def test_unchanged_all_cases_and_charges(self):
        data = {k: case(sale(1, "ETH", ".01" if k[-1] == "0" else ".0096")) for k in cases()}
        x = analyze(data)
        self.assertEqual((len(x["diagonal"]), len(x["repeats"])), (4, 8))
        self.assertTrue(all(v["delta"]=="0" for v in x["diagonal"].values()))
        self.assertTrue(all(v["exact"]==1 for v in x["repeats"].values()))

    def test_trillionth(self):
        data = cases()
        data["full","kucoin","kucoin","0"] = case(sale(1, "SOL", ".000000000001"))
        self.assertEqual(analyze(data)["diagonal"]["full|0"]["delta"], "0.000000000001")

    def test_bad_inputs(self):
        key = ("full", "kucoin", "kucoin", "0")
        data = cases()
        del data[key]
        with self.assertRaises(ValueError):
            analyze(data)
        r = sale(1, "ETH", ".01")
        for invalid in (case(r, r), case(dict(r, credit="NaN")), case(dict(r, debit=".4")),
                        dict(case(r), cash="0")):
            with self.assertRaises(ValueError):
                analyze({**data, key: invalid})


def audit():
    # Original controls only. The lead supplies all four paths to analyze().
    folder = Path(__file__).resolve().parents[3] / "ideas/round59"
    raw = (folder / "Agreement.json").read_bytes()
    assert sha256(raw).hexdigest() == "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
    agreement = json.loads(raw)
    def read(name):
        data = (folder / name).read_bytes()
        assert sha256(data).hexdigest() == agreement["files"][name]
        for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
            yield (r["window"], r["feed"], r["micro"]), r
    data = {k: dict(cash=r["cash"], sales=[]) for k, r in read("Accounts.csv")}
    for k, r in read("Sales.csv"):
        data[k]["sales"].append(r)
    books = {k: _index(case) for k, case in data.items()}
    assert len(books) == 8
    for charge in ("0", "200"):
        for window in ("full", "restart"):
            keys = [(window, feed, charge) for feed in ("kucoin", "binance")]
            x = _compare(books[keys[0]], books[keys[1]], window == "restart")
            a, b = (agreement["comparisons"]["|".join(k)]["net_by_symbol"] for k in keys)
            for symbol in a.keys() | b.keys():
                assert D(x["by_coin"].get(symbol, "0")) == D(a[symbol]) - D(b[symbol])
            print(window, charge, x["delta"], x["by_coin"], x["matched_delta"], x["unmatched_delta"])
            print([(r["decision"], r["symbol"], r["category"], r["delta"]) for r in x["ranked"][:3]])
        for f in ("kucoin", "binance"):
            print(f, charge, _repeats(books["full", f, charge][0], books["restart", f, charge][0]))


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        audit()
    else:
        unittest.main()
