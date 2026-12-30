"""Only invented transactions are used. Reuse frozen test cases, never ledgers."""
from decimal import Decimal as D
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attribute57 import BRIDGE, PLAN, SIDE, bridge, release, tables

assert sha256((release / "Plan.md").read_bytes()).hexdigest() == PLAN
prior = release.parent / "round55/residual"
assert sha256((prior / "attribute55.py").read_bytes()).hexdigest() == (
    "38e3b82a39ab43352f8768ec83fd6b3e4889800343777cbbf19f3d05bfa60f6a")
assert sha256((prior / "test.py").read_bytes()).hexdigest() == (
    "ea7e9d552efe888711e7b4e2a3c7ffdcbfa516c5de63cc0f61d160183bc1e9f3")
previous = run_path(str(prior / "test.py"))
Reconcile, Wrapping = previous["Reconcile"], previous["Wrapping"]


def invented(side, specs):
    assert side in (D(0), SIDE)
    cash = D(8)
    gross = best = D(0)
    coin, book = {}, {}
    for day, symbol, units, sale in specs:
        q, buy, sell = D(units), D(".5"), D(sale)
        debit = q * buy * D("1.001") + side
        credit = q * sell * D(".999") - side
        net = credit - debit
        raw = q * (sell - buy + D(".002"))
        cash += net
        gross += raw
        coin[symbol] = coin.get(symbol, D(0)) + net
        best = max(best, net)
        book[f"2026-08-{day:02d}T00:00Z"] = dict(
            symbol=symbol, reason="time", cap=".62", units=q, buy=buy, sell=sell,
            entry=f"2026-08-{day:02d}T01:00Z", exit=f"2026-08-{day+1:02d}T01:00Z",
            debit=debit, credit=credit, gross=raw, net=net, settled=cash)
    top = min((s for s in coin if coin[s] > 0), key=lambda s: (-coin[s], s), default="")
    account = dict(sales=len(book), cash=cash, top=top, no_asset=cash-coin.get(top, 0),
                   no_zec=cash-coin.get("ZEC", 0), no_best=cash-best, gross=gross,
                   cost=gross+8-cash, missing="0", unresolved="0")
    return account, book


def detail(before, after):
    values = bridge(*invented(D(0), before), *invented(SIDE, after))
    return dict(zip(BRIDGE[3:], values, strict=True))


def sample(symbol, sale):
    data = previous["synthetic"](symbol, ".01")
    for k in data[0]:
        data[0][k][""], data[1][k] = invented(SIDE if k[2] == "200" else D(0),
                                               [(1, symbol, "1", sale)])
    return data


class FeeBridge(unittest.TestCase):
    def test_fixed_size_direct_charge_and_exact_ratios(self):
        s = [(1, "ZEC", "1", ".54")]
        r = detail(s, s)
        self.assertEqual(r["direct_fixed_delta"], D("-.0004"))
        self.assertEqual(r["extra_margin"], D(".03856"))
        self.assertEqual(r["base_margin"], D(".03896"))
        self.assertEqual(r["margin_delta"], r["direct_fixed_delta"])
        self.assertEqual(r["gross_delta"], 0)
        self.assertEqual(r["cost_delta"], D(".0004"))
        self.assertEqual(r["base_cost_to_gross"], str(Fraction(304, 4200)))
        self.assertEqual(r["extra_top_to_margin"], "1")

    def test_size_lost_and_added_no_double_count(self):
        same = (1, "SOL", "1", ".49")
        r = detail([same, (3, "ZEC", "1", ".54"), (5, "ETH", "1", ".46")],
                   [same, (3, "ZEC", ".99", ".54"), (7, "BTC", "1", ".51")])
        self.assertEqual([r[k] for k in ("same_size", "resized", "lost", "added")], [1]*4)
        self.assertEqual(r["direct_fixed_delta"], D("-.0012"))
        self.assertEqual(r["lost_delta"], D(".04096"))
        self.assertEqual(r["added_delta"], D(".00899"))
        self.assertEqual(r["resized_delta"], D("-.0003896"))
        self.assertEqual(r["margin_delta"], D(".0483604"))
        self.assertGreater(Fraction(r["extra_top_to_margin"]), 1)
        self.assertEqual(r["base_top_to_margin"], "")

    def test_empty_zero_negative_or_absent_denominator(self):
        for rows in ([], [(1,"SOL","1",".498")], [(1,"SOL","1",".46")]):
            r = detail(rows, rows)
            self.assertEqual(r["base_cost_to_gross"], "")
            self.assertEqual(r["extra_top_to_margin"], "")
            self.assertEqual(r["direct_fixed_delta"], -D(".0004")*len(rows))
        one = [(1, "BTC", "1", ".54")]
        self.assertEqual(detail(one, [])["direct_fixed_delta"], 0)
        self.assertEqual(detail([], one)["margin_delta"], D(".03856"))

    def test_reject_changed_symbol_price_or_missing_records(self):
        s = [(1, "BTC", "1", ".54")]
        for changed in ([(1, "ETH", "1", ".54")], [(1, "BTC", "1", ".53")]):
            with self.assertRaises(AssertionError):
                detail(s, changed)
        acc, sales = invented(SIDE, s)
        acc["missing"] = "1"
        with self.assertRaises(AssertionError):
            bridge(*invented(D(0), s), acc, sales)

    def test_all_tables_match_prior_schema(self):
        samples = sample("ETH", ".55"), sample("ZEC", ".54"), sample("ZEC", ".54")
        old = previous["tables"](*samples)
        new = tables(*samples)
        self.assertEqual(len(new), 10)
        self.assertEqual(len(new["FeeBridge.csv"]), 9)
        self.assertEqual(len(new["Repeated.csv"]), 13)
        for row in old["Repeated.csv"][-4:]:
            self.assertEqual(row[0], "PIP-409")
            row[0] = "PIP-419"
        for name, rows in old.items():
            self.assertEqual(rows, new[name])


if __name__ == "__main__":
    unittest.main(verbosity=2)
