"""Independent exact accounting from recorded sales, without replaying a strategy."""
import csv
from decimal import Decimal
from fractions import Fraction as F
from itertools import product
from pathlib import Path


RULES = ("daily", "25", "27", "29", "31", "35", "37", "41", "43")
KEYS = frozenset(product(RULES, ("full", "restart"), ("kucoin", "binance"), (0, 200)))
FILES = {name: ("source/Sales.csv" if name == "daily" else f"ideas/round{name}/critic/Sales.csv")
         for name in RULES}


def _index(rows, required):
    reports = {}
    for r in rows:
        key = r["rule"], r["window"], r["feed"], r["micro"]
        assert type(key[3]) is int and key in required and key not in reports, ("case", key)
        reports[key] = r
    assert reports.keys() == required, ("missing reports", required - reports.keys())
    return reports


def _archive(p):
    ledgers = {key: [] for key in KEYS}
    for rule, relative in FILES.items():
        with (p / relative).open(encoding="utf-8-sig", newline="") as src:
            reader = csv.DictReader(src, strict=True)
            assert len(set(reader.fieldnames)) == len(reader.fieldnames)
            for sale in reader:
                if rule == "daily":
                    if sale["mode"] != "daily" or sale["signal"] != sale["execution"]:
                        continue
                    feed = sale["execution"]
                else:
                    feed = sale["feed"]
                key = rule, sale["window"], feed, int(sale["micro"])
                assert key in ledgers and None not in sale, (relative, key)
                ledgers[key].append(sale)
    return ledgers


def _audit(key, raw, report):
    assert raw, ("missing sales", key)
    fee = F(key[3], 1_000_000)
    cash = F(8)
    seen = set()
    trades = []
    totals = {"net": {}, "gross": {}}
    for t in raw:
        name = t["symbol"]
        assert name and t["entry"] and t["entry"] not in seen, ("duplicate or blank entry", key)
        seen.add(t["entry"])
        qty, buy, sell, debit, credit, net, gross, settled = (
            F(t[field]) for field in "units buy sell debit credit net gross settled".split())
        assert min(qty, buy, sell) > 0
        acquired, disposed = qty * buy, qty * sell
        assert acquired * 1001 + 1000 * fee == debit * 1000, ("debit", key)
        assert disposed * 999 - 1000 * fee == credit * 1000, ("credit", key)
        assert credit - debit == net, ("net", key)
        cash += net
        assert cash == settled, ("settlement", key)
        execution = disposed - acquired
        assert gross >= execution > net, ("negative cost", key)
        trades.append((name, net, execution, gross))
        for field, value in (("net", net), ("gross", gross)):
            group = totals[field]
            group[name] = group.get(name, 0) + value

    def expect(field, value):
        x = report[field]
        kind = Decimal if isinstance(value, F) else type(value)
        assert type(x) is kind and x == value, (key, field, x, value)

    expect("sales", len(trades))
    expect("cash", cash)
    for field, amounts in totals.items():
        best = max(amounts.values())
        leader = min(name for name, amount in amounts.items() if amount == best) if best > 0 else ""
        expect(field + "_leader", leader)
        # Rebuild the retained path directly. Fixed charges on deleted sales
        # disappear along with those sales. No inserted replacement trades.
        keep = [t for t in trades if t[0] != leader]
        after, no_fees, before = (sum((t[j] for t in keep), F(8)) for j in (1, 2, 3))
        prefix = field + "_drop_"
        expect(prefix + "sales", len(keep))
        expect(prefix + "cash", after)
        expect(prefix + "no_fees", no_fees)
        expect(prefix + "gross_cash", before)
        expect(prefix + "fees", no_fees - after)
        expect(prefix + "drag", before - no_fees)
        assert cash - after == totals["net"].get(leader, 0)


def check(p: Path, rows: list[dict]) -> int:
    """Return distinct case count. Each requires 16 exact report fields."""
    reports = _index(rows, KEYS)
    books = _archive(p)
    for key, raw in books.items():
        _audit(key, raw, reports[key])
    return len(reports)


def tests():
    """Invented two-leader ledger, nonpositive and tie controls, and tampering."""
    key = ("25", "full", "kucoin", 200)
    ident = dict(zip(("rule", "window", "feed", "micro"), key))

    def trade(i, symbol, sell, credit, net, gross, settled):
        return dict(entry=str(i), symbol=symbol, units="1", buy=".5", sell=sell, debit=".5007",
                    credit=credit, net=net, gross=gross, settled=settled)

    def dropped(prefix, n, *amounts):
        names = ("cash", "no_fees", "gross_cash", "fees", "drag")
        return {prefix + "_drop_sales": n,
                **{prefix + "_drop_" + k: Decimal(x) for k, x in zip(names, amounts, strict=True)}}

    a = trade(1, "A", ".505", ".504295", ".003595", ".0065", "8.003595")
    b = trade(3, "B", ".509", ".508291", ".007591", ".0105", "8.014781")
    c = trade(4, "C", ".498", ".497302", "-.003398", "-.0005", "8.011383")
    raw = [a, a | dict(entry="2", settled="8.007190"), b, c]
    report = (ident | dict(sales=4, cash=Decimal("8.011383"), net_leader="B", gross_leader="A")
              | dropped("net", 3, "8.003792", "8.008", "8.0125", ".004208", ".0045")
              | dropped("gross", 2, "8.004193", "8.007", "8.010", ".002807", ".003"))
    _audit(key, raw, report)
    tie = ident | dict(sales=2, cash=Decimal("8.007190"), net_leader="A", gross_leader="A")
    loss = ident | dict(sales=1, cash=Decimal("7.996602"), net_leader="", gross_leader="")
    for prefix in ("net", "gross"):
        tie.update(dropped(prefix, 1, "8.003595", "8.005", "8.0065", ".001405", ".0015"))
        loss.update(dropped(prefix, 1, "7.996602", "7.998", "8", ".001398", ".002"))
    _audit(key, [a | dict(symbol="B"), raw[1]], tie)
    _audit(key, [c | dict(gross="0", settled="7.996602")], loss)
    count = 3

    def reject(fn, *args):
        try:
            fn(*args)
        except AssertionError:
            return 1
        raise AssertionError("tampered result accepted")

    for field, x in report.items():
        if field in ident:
            continue
        bad = "C" if isinstance(x, str) else x + (1 if type(x) is int else Decimal(".000001"))
        count += reject(_audit, key, raw, report | {field: bad})
    for altered in ([], raw[:-1], [a, a, b, c], [a | dict(debit=".500699"), *raw[1:]],
                    [a | dict(settled="8.003594"), *raw[1:]], [a | dict(gross=".0064"), *raw[1:]]):
        count += reject(_audit, key, altered, report)
    count += reject(_index, [report, report], {key})
    count += reject(_index, [], {key})
    return count
