"""Recover the fixed four-month blocks from two pinned exit-month ledgers."""
from calendar import monthrange
import csv
from datetime import datetime
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path


BASE = Path(__file__).resolve().parents[2]
PINS = {
    "round43": "61f4e60625ca4e7aaa1a63b7e59308fa4fa7bc48805b3fd6eb3dba0b29a046fc",
    "round44": "702b2eb69a5fec50a1377ba4dc9461b43729bb890b1efb46337d398f36954962",
}
RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
PANELS = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
FULL = tuple(f"2025-{m:02}" for m in range(8, 13)) + tuple(f"2026-{m:02}" for m in range(1, 12))
CALENDAR = {"full": FULL, "restart": FULL[-4:]}
KEYS = {(rule, window, feed, micro) for rule, feed, micro in PANELS for window in CALENDAR}


def _archive():
    tables = {key: {} for key in KEYS}
    for folder, pin in PINS.items():
        data = (BASE / folder / "Months.csv").read_bytes()
        if sha256(data).hexdigest() != pin:
            raise ValueError(f"{folder} month table changed")
        for row in csv.DictReader(StringIO(data.decode("utf-8-sig"))):
            rule = row["rule"] if folder == "round43" else "r43"
            key = rule, row["window"], row["feed"], row["micro"]
            month = row["month"]
            if key not in tables or month in tables[key] or month not in CALENDAR[key[1]]:
                raise ValueError("duplicate or unexpected month")
            if folder == "round43":
                days = monthrange(*map(int, month.split("-")))[1]
                if (row["complete"] != "1" or int(row["calendar_days"]) != days
                        or int(row["reviews"]) != days * 4):
                    raise ValueError("incomplete month")
            tables[key][month] = row
    if any(rows.keys() != set(CALENDAR[key[1]]) for key, rows in tables.items()):
        raise ValueError("missing calendar rows")
    return tables


def _monthly(sales, table, expected):
    if table.keys() != set(expected):
        raise ValueError("missing monthly settlement")
    counts = {m: dict(n=0, wins=0, losing_sales=0, net=D(0), gross=D(0)) for m in expected}
    previous = ""
    for sale in sales:
        stamp = sale["exit"]
        dt = datetime.fromisoformat(stamp)
        if dt.strftime("%Y-%m-%dT%H:00Z") != stamp or stamp <= previous or stamp[:7] not in counts:
            raise ValueError("invalid settlement time")
        previous = stamp
        month = counts[stamp[:7]]
        value = D(sale["credit"]) - D(sale["debit"])
        gross = D(sale["gross"])
        if not value.is_finite() or not gross.is_finite() or value != D(sale["net"]):
            raise ValueError("unresolved or inconsistent sale")
        month["n"] += 1
        month["wins"] += value > 0
        month["losing_sales"] += value < 0
        month["net"] += value
        month["gross"] += gross
    for month, row in table.items():
        check = counts[month]
        if check["n"] != int(row["sales"]) or check["net"] != D(row["net"]):
            raise ValueError(f"archived count or net mismatch in {month}")
        if "wins" in row and (check["wins"] != int(row["wins"]) or check["gross"] != D(row["gross"])
                              or check["gross"] - check["net"] != D(row["cost"])):
            raise ValueError(f"archived wins, gross or cost mismatch in {month}")
    return counts


def _block(table, checked, months):
    if len(set(months)) != 4 or len(months) != 4:
        raise ValueError("expected four distinct settlement months")
    nets = [D(table[m]["net"]) for m in months]
    counts = [int(table[m]["sales"]) for m in months]
    return dict(n=sum(counts), net=format(sum(nets), "f"), count_months=len(months),
                positive_months=sum(v > 0 for v in nets), losses=sum(v < 0 for v in nets),
                empty_months=counts.count(0),
                flat_months=sum(v == 0 and n > 0 for n, v in zip(counts, nets)),
                losing_sales=sum(checked[m]["losing_sales"] for m in months))


def analyze(cases):
    if cases.keys() != KEYS:
        raise ValueError("expected all 72 signed histories")
    tables = _archive()
    results = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for rule, feed, fee in PANELS:
            blocks = {}
            for window, labels in (("full", "ABCD"), ("restart", "R")):
                key = (rule, window, feed, fee)
                months = CALENDAR[window]
                checked = _monthly(cases[key], tables[key], months)
                for i, label in enumerate(labels):
                    blocks[label] = _block(tables[key], checked, months[4*i:4*i+4])
            results["|".join((rule, feed, fee))] = blocks
    return results
