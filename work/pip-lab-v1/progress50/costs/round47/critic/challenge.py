"""PIP-390 independent reconstruction. All money and reported rates are exact."""
import csv
from collections import defaultdict
from fractions import Fraction as F
from itertools import product
from pathlib import Path


FILES = {"daily": "source/Sales.csv",
         **{n: f"ideas/round{n}/critic/Sales.csv" for n in ("25", "27", "29", "31", "35", "37", "41", "43")}}
BASES = tuple(product(FILES, ("full", "restart"), ("kucoin", "binance"), (0, 200)))
SCOPES = ("whole", "dropped")
MONEY = "principal gross net fees drag expense deficit gap needed priced_amount".split()
RATES = dict(fee_pct="fees", drag_pct="drag", hurdle_pct="expense", gross_pct="gross",
             uplift_pct="needed", priced_pct="priced_amount")


def _read(p):
    books = {k: [] for k in BASES}
    for rule, path in FILES.items():
        with (p / path).open(encoding="utf-8-sig", newline="") as stream:
            source = csv.DictReader(stream, strict=True)
            assert len(source.fieldnames) == len(set(source.fieldnames))
            for row in source:
                if rule == "daily":
                    if row["mode"] != "daily" or row["execution"] != row["signal"]:
                        continue
                    feed = row["execution"]
                else:
                    feed = row["feed"]
                key = rule, row["window"], feed, int(row["micro"])
                assert key in books and None not in row, ("unexpected sale", key)
                books[key].append(row)
    return books


def _ledger(key, raw):
    """Validate paid amounts before identifying the single original positive leader."""
    assert raw, ("missing whole ledger", key)
    fee = F(key[3], 1_000_000)
    ending = F(8)
    per_coin = defaultdict(F)
    trades, seen = [], set()
    for row in raw:
        name, stamp = row["symbol"], row["entry"]
        assert name and stamp and stamp not in seen, ("missing or repeated trade", key)
        seen.add(stamp)
        qty, buy, sell, debit, credit, gross, net, settled = (
            F(row[field]) for field in "units buy sell debit credit gross net settled".split())
        assert min(qty, buy, sell) > 0
        buy_value, sale_value = qty * buy, qty * sell
        assert 1000 * (debit - fee) == 1001 * buy_value, ("buy cash", key)
        assert 1000 * (credit + fee) == 999 * sale_value, ("sale cash", key)
        assert credit - debit == net and ending + net == settled, ("settlement", key)
        ending = settled
        per_coin[name] += net
        # Strip out actual charges by comparing the recorded cash legs with
        # the adjusted price legs. Keep recorded price effects separate.
        charged = (debit - buy_value) + (sale_value - credit)
        drag = gross - (sale_value - buy_value)
        assert charged > 0 and drag >= 0 and net + charged + drag == gross
        trades.append((name, buy_value, gross, net, charged, drag))
    highest = max(per_coin.values())
    leader = min((s for s, value in per_coin.items() if value == highest and value > 0), default="")
    return leader, trades


def _verify(row, leader, trades):
    assert row["scope"] in SCOPES and row["leader"] == leader, "wrong omission"
    kept = [t for t in trades if row["scope"] == "whole" or t[0] != leader]
    n = len(kept)
    assert type(row["sales"]) is int and row["sales"] == n, "sale denominator"
    assert all(type(row[k]) is F for k in MONEY), "missing or inexact money"
    p, g, net, fees, drag = (sum((sale[i] for sale in kept), F(0)) for i in range(1, 6))
    assert (row["principal"], row["gross"], row["net"]) == (p, g, net), "ledger amounts"
    assert (row["fees"], row["drag"], row["expense"]) == (fees, drag, g - net), "expense split"
    assert row["deficit"] == (abs(g) if g < 0 else 0), "negative gross"
    assert row["gap"] == -net and row["needed"] == (abs(net) if net < 0 else 0), "signed gap"
    assert row["exceeds"] is (g < 0) and row["exceeds"] is (row["needed"] > fees + drag)
    assert 999 * row["priced_amount"] == 1000 * row["needed"], "incremental commission"
    for field, component in (RATES | {"cents": "needed", "priced_cents": "priced_amount"}).items():
        divisor = n if field.endswith("cents") else p
        if n:
            assert divisor > 0 and type(row[field]) is F, field
            assert row[field] * divisor == 100 * row[component], ("wrong denominator", field)
        else:
            assert divisor == 0 and row[field] is None, ("undefined without sales", field)


def _cases(books, rows):
    indexed = {}
    for row in rows:
        k = row["rule"], row["window"], row["feed"], row["micro"]
        pair = k, row["scope"]
        assert type(k[3]) is int and k in books and pair not in indexed, ("unexpected or duplicate", pair)
        indexed[pair] = row
    assert indexed.keys() == set(product(books, SCOPES)), "incomplete scope grid"
    for key, raw in books.items():
        leader, trades = _ledger(key, raw)
        for scope in SCOPES:
            _verify(indexed[key, scope], leader, trades)
    return len(indexed)


def check(p: Path, rows) -> int:
    return _cases(_read(p), rows)


def tests():
    """Synthetic only. Include sign, empty omission, false denominator and duplicate attacks."""
    key = ("25", "full", "kucoin", 0)
    ident = dict(zip(("rule", "window", "feed", "micro"), key))
    first = dict(symbol="A", entry="one", units="2", buy=".25", sell=".245",
                 debit=".5005", credit=".48951", gross="-.008", net="-.01099", settled="7.98901")
    loss = dict(ident, scope="whole", leader="", sales=1, principal=F(1, 2),
                gross=F("-.008"), net=F("-.01099"), fees=F(".00099"), drag=F(".002"),
                expense=F(".00299"), deficit=F(".008"), gap=F(".01099"), needed=F(".01099"),
                fee_pct=F(".198"), drag_pct=F(".4"), hurdle_pct=F(".598"), gross_pct=F("-1.6"),
                cents=F("1.099"), uplift_pct=F("2.198"), priced_amount=F(1099, 99900),
                priced_cents=F(1099, 999), priced_pct=F(2198, 999), exceeds=True)
    retained = loss | dict(scope="dropped")
    assert _cases({key: [first]}, [loss, retained]) == 2
    better = first | dict(sell=".255", credit=".50949", net=".00899", gross=".012", settled="8.00899")
    gain = loss | dict(leader="A", gross=F(".012"), net=F(".00899"), fees=F(".00101"),
                       expense=F(".00301"), deficit=F(0), gap=F("-.00899"), needed=F(0),
                       fee_pct=F(".202"), hurdle_pct=F(".602"), gross_pct=F("2.4"),
                       cents=F(0), uplift_pct=F(0), priced_amount=F(0), priced_cents=F(0),
                       priced_pct=F(0), exceeds=False)
    empty = (ident | dict(scope="dropped", leader="A", sales=0, exceeds=False)
             | dict.fromkeys(MONEY, F(0)) | dict.fromkeys([*RATES, "cents", "priced_cents"]))
    assert _cases({key: [better]}, [empty, gain]) == 2
    tie = [better | dict(symbol="Z"), better | dict(entry="two", settled="8.01798")]
    assert _ledger(key, tie)[0] == "A"
    count = 3

    def reject(raw, rows):
        try:
            _cases({key: raw}, rows)
        except AssertionError:
            return 1
        raise AssertionError("mutated example accepted")

    for field in (*MONEY, *RATES, "cents", "priced_cents"):
        count += reject([first], [loss | {field: loss[field] + F(1, 1_000_000)}, retained])
    for mutation in (dict(leader="A"), dict(sales=2), dict(exceeds=False),
                     dict(gross_pct=100 * loss["gross"] / 8),
                     dict(hurdle_pct=100 * loss["expense"] / F(".5005")),
                     dict(priced_amount=loss["needed"])):
        count += reject([first], [loss | mutation, retained])
    for raw, rows in (([first, first], [loss, retained]), ([], [loss, retained]),
                      ([first], [loss, loss]), ([first], [loss]),
                      ([better], [gain, empty | dict(cents=F(0))]),
                      ([better], [gain, empty | dict(leader="")]),
                      ([first | dict(credit=".489511")], [loss, retained])):
        count += reject(raw, rows)
    return count
