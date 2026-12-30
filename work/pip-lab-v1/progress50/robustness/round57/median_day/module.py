"""Reconstruct UTC exit-day and exit-month totals and reconcile archived full blocks."""
import csv
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
OLD = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
PRIMARY = OLD + ("r47",)
PINS = {
    "r47": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    "r49": "8857b09fbea0ccbab1a55954dfa976aec81869ce709bb0861e47a7b805c4d282",
    "r51": "9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119",
    "r55": "4624f644c5a0966e07a5b8e88250743af36d4f34956dd994546eb35e2c8305e6",
}
CELLS = tuple(product(("kucoin", "binance"), ("0", "200")))
MONTHS = tuple(f"2025-{m:02}" for m in range(8, 13)) + tuple(f"2026-{m:02}" for m in range(1, 12))
DATES = ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01")


def _verified(path, pin):
    data = (BASE / path).read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError(f"changed evidence: {path}")
    return data


def _table(path, pin):
    return csv.DictReader(StringIO(_verified(path, pin).decode("utf-8-sig")))


def _aggregate(rows):
    days = defaultdict(lambda: [0, D(0)])
    sales, totals = Counter(), defaultdict(D)
    for r in rows:
        stamp = r["exit"]
        if (datetime.fromisoformat(stamp).strftime("%Y-%m-%dT%H:00Z") != stamp
                or stamp[:7] not in MONTHS or r.get("window", "full") != "full"):
            raise ValueError("outside full calendar")
        value = D(r["credit"]) - D(r["debit"])
        if not value.is_finite() or value != D(r["net"]):
            raise ValueError("inconsistent net")
        days[stamp[:10]][0] += 1
        days[stamp[:10]][1] += value
        sales[stamp[:7]] += 1
        totals[stamp[:7]] += D(r["net"])
    months = {month: (sales[month], totals[month]) for month in MONTHS}
    blocks = {}
    for i, label in enumerate("ABCD"):
        sub = [months[m] for m in MONTHS[4*i:4*i+4]]
        by_day = [v for k, v in days.items() if DATES[i] <= k < DATES[i+1]]
        if (sum(n for n, _ in sub) != sum(n for n, _ in by_day)
                or sum(v for _, v in sub) != sum(v for _, v in by_day)):
            raise ValueError("daily and monthly sums disagree")
        blocks[label] = dict(net=format(sum(v for _, v in sub), "f"), sales=sum(n for n, _ in sub),
                             positive_months=sum(v > 0 for _, v in sub),
                             empty_months=sum(n == 0 for n, _ in sub), prior_checked=False)
    return months, blocks


def _original(blocks):
    prior = _table("robustness/round47/Blocks.csv",
                   "9b39452c3be68f31a54551426d205113c8500a81df902fe77bdfc83500de89e8")
    expected = set(product(OLD, CELLS, "ABCD"))
    for r in prior:
        if r["block"] == "R":
            continue
        rule, cell, label = r["rule"], (r["feed"], r["micro"]), r["block"]
        expected.remove((rule, cell, label))
        i = "ABCD".index(label)
        found = blocks[rule, *cell][label]
        if ((r["start"], r["end_exclusive"]) != DATES[i:i+2]
                or D(r["net"]) != D(found["net"])
                or any(int(r[k]) != found[k] for k in ("sales", "positive_months", "empty_months"))):
            raise ValueError(f"PIP-391 block mismatch: {rule} {cell} {label}")
        found["prior_checked"] = True
    if expected:
        raise ValueError("missing PIP-391 block")


def _monthly(months, blocks):
    for rule, pin in PINS.items():
        folder = "ideas/round" + rule[1:] + "/"
        digest = json.loads(_verified(folder + "Release.json", pin))["files"]["Monthly.csv"]
        expected = set(product(CELLS, MONTHS))
        prefix = "delayed" if rule == "r51" else "new"
        for row in _table(folder + "Monthly.csv", digest):
            if row["window"] != "full":
                continue
            cell, month = (row["feed"], row["micro"]), row["month"]
            expected.remove((cell, month))
            pair = int(row[prefix + "_sales"]), D(row[prefix + "_net"])
            if pair != months[rule, *cell][month]:
                raise ValueError(f"monthly discrepancy: {rule} {cell} {month}")
        if expected:
            raise ValueError("incomplete prior monthly coverage")
        for cell in CELLS:
            for result in blocks[rule, *cell].values():
                result["prior_checked"] = True


def _periods(blocks):
    receipt = json.loads(_verified("evidence/round51/Receipt.json",
                "1e1ab86457fabdf50bdd54c87542abe53ab1f839061eb86922e9714631c79435"))["primary"]
    periods = json.loads(_verified("ops/Periods.json",
                "55e53a98c1e67c6b6149d05d490b5f3b177cadbb2898bd4139c2c39e80a4c8ca"))
    for label in ("0", *PRIMARY):
        group = PRIMARY if label == "0" else (label,)
        accounts = [blocks[r, *cell] for r in group for cell in CELLS]
        record = periods[label.removeprefix("r")]["full"]
        if sum(all(D(v[k]["net"]) > 0 for k in "ABCD") for v in accounts) != record["always"]:
            raise ValueError("PIP-405 all-positive history count mismatch")
        for key, bar in zip("ABCD", record["bars"], strict=True):
            values = [D(v[key]["net"]) for v in accounts]
            if ((sum(x > 0 for x in values), sum(x < 0 for x in values), len(values), min(values), max(values))
                    != (bar["gain"], bar["loss"], bar["total"], D(bar["minimum"]), D(bar["maximum"]))):
                raise ValueError(f"PIP-405 block summary mismatch: {label} {key}")
        if label == "0" and (len(accounts) != receipt["cases_per_start"]
                or sum(sum(D(a[k]["net"]) for k in "ABCD") > 0 for a in accounts) != receipt["full_above_cash"]):
            raise ValueError("PIP-405 primary history mismatch")


def analyze(cases):
    if cases.keys() != {(r, *c) for r in (*OLD, *PINS) for c in CELLS}:
        raise ValueError("expected 52 full ledgers")
    months, blocks = {}, {}
    with localcontext() as ctx:
        ctx.prec = 64
        for key, rows in sorted(cases.items()):
            months[key], blocks[key] = _aggregate(rows)
        _original(blocks)
        _monthly(months, blocks)
        _periods(blocks)
    return {"|".join(k): v for k, v in blocks.items()}
