"""Read-only comparison with prior UTC exit-month tables, without ranking months."""
from calendar import monthrange
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
PINS = {
    "ideas/round27/expansion/Monthly.csv": "7a8ac27d86e5cdd6a0ba91901080239e795dc56ae5524ed492cf388eb85025b7",
    "ideas/round29/expansion/Monthly.csv": "45e9efcb0ffff4ee1d28fc53f3e0fa839c378d7df76e57e3e283445b024b4961",
    "ideas/round31/expansion/Monthly.csv": "df1ce2bf2a5b95737c3a0df79fa5e4f17617a9c1dd45d5e4d9124dedb993366f",
    "ideas/round35/expansion/Monthly.csv": "ddd4745566e4e0c1d0ae266af9ebf0af48eed5259c3692bff5819bb87981bffc",
    "ideas/round37/Monthly.csv": "89521f6067790a4f5367f3897e9b9b7fbb292e286fa7409b79b9acb587ed1c9d",
    "ideas/round41/Monthly.csv": "879550798d71dac980d549a97403f06bb0722facc7233e2e7ffa834951b793b2",
}
FULL = tuple(f"2025-{m:02}" for m in range(8, 13)) + tuple(f"2026-{m:02}" for m in range(1, 12))
CALENDAR = {"full": FULL, "restart": FULL[-4:]}
CASES = tuple(product(CALENDAR, ("kucoin", "binance"), ("0", "200")))


def _ledger(sales, months):
    counts = {month: [0, D(0)] for month in months}
    for r in sales:
        month = r["exit"][:7]
        net = D(r["credit"]) - D(r["debit"])
        if not r["exit"].endswith("Z") or month not in counts or net != D(r["net"]):
            raise ValueError("unsettled, misdated or inconsistent supplied sale")
        counts[month][0] += 1
        counts[month][1] += net
    return counts


def _read(path, pin):
    raw = (BASE / path).read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError(f"prior monthly table changed: {path}")
    grouped = {case: {} for case in CASES}
    for r in csv.DictReader(StringIO(raw.decode("utf-8-sig"))):
        case = (r["window"], r["feed"], r["micro"])
        month = r["month"]
        if case not in grouped or month not in CALENDAR[case[0]] or month in grouped[case]:
            raise ValueError(f"invalid monthly table key: {path}")
        grouped[case][month] = r
    return grouped


def _compare(net_by_month, prior, prefix):
    if net_by_month.keys() != prior.keys():
        raise ValueError("incomplete prior calendar")
    for month, (count, net) in net_by_month.items():
        row = prior[month]
        days = monthrange(*map(int, month.split("-")))[1]
        if prefix + "_days" in row and (int(row[prefix + "_days"]) != days
                or int(row[prefix + "_reviews"]) != days * 4):
            raise ValueError(f"partial month {month}")
        if (int(row[prefix + "_sales"]) != count or D(row[prefix + "_net"]) != net
                or int(row[prefix + "_no_sales"]) != int(count == 0)):
            raise ValueError(f"prior settlement mismatch: {month} {prefix}")
    return len(prior)


def analyze(cases):
    reports, supplied = {}, {}
    rules = {"daily", "r25"} | {"r" + path.split("/")[1][-2:] for path in PINS}
    if cases.keys() != {(rule, *case) for rule in rules for case in CASES}:
        raise ValueError("unexpected set of case identities")
    with localcontext() as ctx:
        ctx.prec = 64
        for case in sorted(cases):
            months = CALENDAR[case[1]]
            reports["|".join(case)] = dict(checked=0, comparisons=0, expected=len(months),
                                           tables={}, coverage="no comparable table")
            if case[0] != "r25":
                supplied[case] = _ledger(cases[case], months)
        for path, pin in PINS.items():
            rule = "r" + path.split("/")[1][-2:]
            prior = _read(path, pin)
            for case, months in prior.items():
                for label, prefix in (("daily", "old"), (rule, "dual" if rule == "r27" else "new")):
                    key = (label, *case)
                    count = _compare(supplied[key], months, prefix)
                    report = reports["|".join(key)]
                    report["tables"][path] = count
                    report["checked"] = count
                    report["comparisons"] += count
                    report["coverage"] = "complete"
    return reports
