"""Audit the six retained account grids only. No lot-level records or repricing."""
from collections import Counter
import csv
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
PINS = {
    25: ("7027ae8cd9cdec1c8c1cd4434449473190423bcfcbbab574ae97430f125fb1ca",
         "3138847117b2c0884c161f7ea4f75a41b44797e9d19db65cc09adff1748d0494"),
    27: ("69bad9eae77526ef266ded0c32037eb6dea4811a880639b85babae975c0770ad",
         "7cafb61e64e98dcaec7a4e3071d8c88c11c8766149f4c6de1af98e48bca6ed87"),
    29: ("92dce3cc484c2dadc4308678e4507efdf8886ffa15b6cd36b5daec591cf833fa",
         "42effa372b3de7a5a32959b4e7c5c155897461485eb52af26fd07bfacdfbbd24"),
    31: ("2e94042079d88e30b465b362bd9241fdaf4f9f91bff15e10e6bc14633bfa1c4e",
         "49a71b6b1f2921d76a078c023802d0a5de619a5b9188da02ee719db767835765"),
    35: ("db41eb07bb98961b8c495f9df7e834b2f15f871f6d47cdd0a67b79103bdea164",
         "e841b7f75f29a25753185d97f92c326c835d2bfc44de5439dd6a64da94c99b20"),
    37: ("819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5",
         "d10e536304ffd6b29bc22f831af7ddab77cf10b53122022e7eac164a025d016c"),
}
SOURCES = {f"ideas/round{n}/{name}": pin for n, pins in PINS.items()
           for name, pin in zip(("Plan.md", "Accounts.csv"), pins, strict=True)}
WINDOWS, FEEDS, FEES = ("full", "restart"), ("kucoin", "binance"), ("0", "200")
GRID = set(product(WINDOWS, FEEDS, FEES))
INITIAL, FLOOR, CAP, RATE = D(8), D("0.42"), D("0.62"), D("0.001")
MONEY = "cash passive no_best no_asset no_zec control gross cost drawdown outstanding_debit remaining_cash".split()
COUNTS = "sales positive stops missing unresolved refused_close refused_open".split()


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _read(n, name):
    key = f"ideas/round{n}/{name}"
    expected = SOURCES[key]
    path = ROOT / key
    _require(path.resolve() == path, "Source alias")
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == expected, "Changed source " + key)
    return data.decode("utf-8")


def _grid(n):
    plan = _read(n, "Plan.md").lower()
    terms = ("$8", "principal", "minimum", "42¢", "62¢", "10%", "$0.0002", "per side",
             "commission", "adverse", "passive sol", "100", "positive", "zero", "august 1", "2025")
    _require(all(t in plan for t in terms) and plan.count("0.1%") == 2
             and ("december 1, 2026" in plan or "november 30, 2026" in plan), "Plan terms")
    reader = csv.DictReader(StringIO(_read(n, "Accounts.csv")), strict=True)
    expected = set(MONEY + COUNTS + "window feed micro top problem".split())
    if n == 25:
        expected.add("budget")
    _require(set(reader.fieldnames) == expected and len(reader.fieldnames) == len(expected), "Columns")
    rows = {}
    for r in reader:
        key = r["window"], r["feed"], r["micro"]
        _require(key in GRID and key not in rows and None not in r and None not in r.values(), "Case key")
        for field in MONEY:
            _require(re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", r[field]), "Missing or malformed money")
            r[field] = D(r[field])
        for field in COUNTS + (["budget"] if n == 25 else []):
            _require(re.fullmatch("[0-9]+", r[field]), "Invalid count")
            r[field] = int(r[field])
        rows[key] = r
    _require(rows.keys() == GRID, "Incomplete case grid")
    return rows


def _settled(r):
    cash, sales = r["cash"], r["sales"]
    _require(r["missing"] == r["unresolved"] == r["outstanding_debit"] == 0
             and not r["problem"] and r["remaining_cash"] == cash, "Unsettled case")
    _require(sales > 0 and 0 <= r["positive"] <= sales and 0 <= r["stops"] <= sales, "Sales counts")
    extra = D(r["micro"]) / 1_000_000
    # Only a necessary cost floor. Totals cannot reveal each principal or commission.
    _require(r["cost"] >= sales * (2*extra + FLOOR*RATE), "Cost below entry commission and fixed fees")
    _require(cash == INITIAL + r["gross"] - r["cost"], "Gross-to-net residual")
    _require(r["no_best"] <= cash and (r["no_best"] < cash) == bool(r["positive"]),
             "Best positive sale deduction")
    _require(r["top"] in ("", "BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
             and r["no_asset"] <= min(cash, r["no_zec"])
             and (r["no_asset"] < cash) == bool(r["top"])
             and (r["top"] != "ZEC" or r["no_asset"] == r["no_zec"]), "Top asset deduction")


def _compare(grids):
    _require(tuple(sorted(grids)) == tuple(PINS), "Expected six plans")
    controls, ties = {}, []
    counts = {w:Counter() for w in WINDOWS}
    fees = Counter()
    for n, rows in grids.items():
        _require(rows.keys() == GRID, "Missing or additional case")
        for key, r in rows.items():
            window, feed, micro = key
            _require(key == (r["window"], r["feed"], r["micro"]), "Detached account")
            _settled(r)
            cash, daily, passive = r["cash"], r["control"], r["passive"]
            _require(controls.setdefault(key, (daily, passive)) == (daily, passive), "Mismatched control")
            shown = [v.quantize(D("0.01"), rounding=ROUND_HALF_EVEN) for v in (cash, daily)]
            if shown[0] == shown[1] and cash != daily:
                ties.append(dict(round=n, window=window, feed=feed, micro=int(micro),
                                 cash=str(cash), daily=str(daily), displayed=str(shown[0])))
            fees[micro] += 1
            counts[window].update(dict(rows=1, positive_gross=r["gross"]>0, above_start=cash>INITIAL,
                above_passive=cash>passive, above_daily=cash>daily, above_daily_rounded=shown[0]>shown[1],
                above_all=cash>max(INITIAL, daily, passive), at_least_100=r["sales"]>=100,
                no_best_above_start=r["no_best"]>INITIAL, no_asset_above_start=r["no_asset"]>INITIAL,
                no_positive_sale=not r["positive"], no_positive_asset=not r["top"]))
    for window, feed in product(WINDOWS, FEEDS):
        _require(controls[window,feed,"0"][1] - controls[window,feed,"200"][1] == D("0.0004"),
                 "Passive fee difference")
    return dict(scope="Six historical Ideas trials, eight settled cases each. Restarts overlap full periods.",
                rounds=list(grids), settled=sum(fees.values()), rows_per_extra_micro_usd_per_side=dict(fees),
                terms_usd=dict(start=str(INITIAL), minimum_principal=str(FLOOR), maximum_debit=str(CAP),
                               cash_cap="10%", adverse_each_way="0.1%", commission_each_way="0.1%",
                               extra_each_way=["0", "0.0002"]),
                matched_control_pairs=len(controls), passive_differences_checked=4,
                missing=0, unresolved=0, residuals=0, by_window={w:dict(v) for w,v in counts.items()},
                hidden_daily_differences=ties,
                limits="Plans establish sizing. Totals check consistency only. Individual lots, fees and winning contributions cannot be reconstructed.")


def proof():
    with localcontext() as ctx:
        ctx.prec = 50
        return _compare({n:_grid(n) for n in PINS})
