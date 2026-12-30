"""Compare restart daily price sources with each original nomination list fixed."""
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from itertools import product
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[3] / "source"
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")


def _archive(name):
    groups = defaultdict(dict)
    with (SOURCE / name).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["window"] != "restart" or row["mode"] != "daily":
                continue
            group = groups[row["signal"], row["execution"], row["micro"]]
            d = row["decision"]
            if d in group:
                raise ValueError("duplicate archived decision")
            group[d] = row
    if set(groups) != set(product(FEEDS, FEEDS, FEES)):
        raise ValueError("unexpected archive coverage")
    return groups


def _account(reviews, sales):
    bought = {d for d, r in reviews.items() if r["status"] == "bought"}
    if bought != sales.keys():
        raise ValueError("unmatched purchase review")
    cash = D(8)
    result = {}
    for d in sorted(sales):
        r = sales[d]
        if r["symbol"] != reviews[d]["symbol"] or D(r["units"]) <= 0:
            raise ValueError("unmatched nomination or invalid quantity")
        net = D(r["credit"]) - D(r["debit"])
        cash += net
        if net != D(r["net"]) or cash != D(r["settled"]):
            raise ValueError("sale cash mismatch")
        result[d, r["symbol"], r["entry"]] = r
    return result, cash - 8


def _compare(mr, cr, ms, cs):
    if mr.keys() != cr.keys() or any(mr[d]["symbol"] != cr[d]["symbol"] for d in mr):
        raise ValueError("nominations or review times changed")
    changes = Counter(mr[d]["status"] + "->" + cr[d]["status"]
                      for d in mr if mr[d]["status"] != cr[d]["status"])
    m, mn = _account(mr, ms)
    c, cn = _account(cr, cs)
    common = m.keys() & c.keys()
    changed = Counter()
    qty_delta = defaultdict(D)
    exit_time = reason = either = 0
    for k in sorted(common):
        a, b = m[k], c[k]
        diff = D(b["units"]) - D(a["units"])
        if diff:
            changed[a["symbol"]] += 1
            qty_delta[a["symbol"]] += diff
        exit_time += a["exit"] != b["exit"]
        reason += a["reason"] != b["reason"]
        either += (a["exit"], a["reason"]) != (b["exit"], b["reason"])
    return dict(reviews=len(mr), changed_status=sum(changes.values()), transitions=dict(changes),
                shared=len(common), matched_only=len(m) - len(common), crossed_only=len(c) - len(common),
                changed_units=sum(changed.values()), changed_units_by_coin=dict(changed),
                unit_delta_by_coin={k: format(v, "f") for k, v in qty_delta.items()},
                changed_exit=either, changed_exit_hour=exit_time, changed_reason=reason,
                matched_net=format(mn, "f"), crossed_net=format(cn, "f"),
                crossed_minus_matched_net=format(cn - mn, "f"))


def analyze(rows):
    reviews, sales = _archive("Reviews.csv"), _archive("Sales.csv")
    origin = datetime(2026, 8, 1, tzinfo=UTC)
    clock = {(origin + timedelta(hours=i * 6)).strftime("%Y-%m-%dT%H:%MZ") for i in range(488)}
    if any(group.keys() != clock for group in reviews.values()):
        raise ValueError("review clock incomplete")
    expected = {(s, fee, d): row for (s, e, fee), group in sales.items() if s == e
                for d, row in group.items()}
    for r in rows:
        original = expected.pop((r["signal"], r["micro"], r["decision"]), None)
        if original is None or any(r[field] != value for field, value in original.items()):
            raise ValueError("supplied purchase differs from archived matched sale")
    if expected:
        raise ValueError("supplied purchases incomplete")
    result = {}
    for signal, fee in product(FEEDS, FEES):
        other = next(f for f in FEEDS if f != signal)
        own, cross = (signal, signal, fee), (signal, other, fee)
        if len(sales[own]) != 35:
            raise ValueError("matched daily restart count changed")
        result[signal + "|" + fee] = _compare(reviews[own], reviews[cross], sales[own], sales[cross])
    return result
