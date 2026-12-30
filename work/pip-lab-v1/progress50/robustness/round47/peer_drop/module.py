"""Separate reviewed behavior from source labels on the shared D and R clocks."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
START = "2026-08-01T00:00Z"
CLOCK = tuple((datetime.fromisoformat(START) + timedelta(hours=6*i)).strftime("%Y-%m-%dT%H:00Z")
              for i in range(488))


def _load(rule):
    folder = ROOT / ("source" if rule == "daily" else "ideas/round" + rule[1:])
    reviews = {}
    with (folder / "Reviews.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if rule == "daily":
                if row["signal"] != row["execution"] or row["mode"] != "daily":
                    continue
                feed = row["signal"]
            else:
                feed = row["feed"]
            d = row["decision"]
            if d < START:
                continue
            group = reviews.setdefault((row["window"], feed, row["micro"]), {})
            if d in group:
                raise ValueError("Duplicate review")
            group[d] = row["symbol"], row["status"], row["used"]
    return reviews


def _purchases(rows, reviews):
    actual = {}
    for sale in rows:
        d = sale["decision"]
        if d < START:
            continue
        if d in actual:
            raise ValueError("Duplicate purchase decision")
        actual[d] = (sale["symbol"], sale["entry"], D(sale["units"]), D(sale["buy"]), D(sale["debit"]))
    if {d: data[0] for d, data in actual.items()} != {
            d: symbol for d, (symbol, status, _) in reviews.items() if status == "bought"}:
        raise ValueError("Review and purchase membership differ")
    return actual


def _blocker(rule, d, review, sales):
    coin, status, _ = review
    if status == "busy":
        prior = [s for s in sales if s["entry"] <= d <= s["exit"]]
        if len(prior) != 1:
            raise ValueError("Unexplained occupancy")
        sale = prior[0]
        ordinary = datetime.fromisoformat(sale["entry"]) + timedelta(hours=24)
        renewed = rule == "r43" and datetime.fromisoformat(sale["exit"]) > ordinary
        return dict(reason="occupancy", entry=sale["entry"], exit=sale["exit"],
                    symbol=sale["symbol"], inherited=sale["entry"] < START,
                    renewed=renewed, requires_extension=renewed and datetime.fromisoformat(d) > ordinary)
    if status == "budget":
        proposed = datetime.fromisoformat(d) + timedelta(hours=1)
        prior = [s for s in sales if s["symbol"] == coin and
                 proposed - timedelta(hours=168) < datetime.fromisoformat(s["entry"]) < proposed]
        if rule != "r25" or len(prior) != 1 or D(prior[0]["debit"]) + D(".42") <= D(".62"):
            raise ValueError("Unexplained weekly budget refusal")
        sale = prior[0]
        return dict(reason="budget", entry=sale["entry"], symbol=coin, debit=sale["debit"],
                    inherited=sale["entry"] < START)
    return None


def _compare(rule, left, right, full, reset, clock=CLOCK):
    if tuple(left) != clock or tuple(right) != clock:
        raise ValueError("Missing, unordered or unexpected review")
    buys_d, buys_r = _purchases(full, left), _purchases(reset, right)
    difference = [d for d in clock if left[d][:2] != right[d][:2]]
    metadata = sum(left[d][:2] == right[d][:2] and left[d][2] != right[d][2] for d in clock)
    buy_changes = [d for d in clock if buys_d.get(d) != buys_r.get(d)]
    first = difference[0] if difference else ""
    blocks = []
    for d in difference:
        for label, reviews, sales in (("D", left, full), ("R", right, reset)):
            blocker = _blocker(rule, d, reviews[d], sales)
            if blocker:
                blocks.append(dict(blocker, window=label, decision=d))
    pick_d, status_d, used_d = left[first] if first else ("", "", "")
    pick_r, status_r, used_r = right[first] if first else ("", "", "")
    choices = {status_d, status_r}
    if pick_d != pick_r:
        mechanism = "nomination_memory" if rule == "r31" else "nomination"
    elif "busy" in choices:
        mechanism = "occupancy"
    elif "budget" in choices:
        mechanism = "budget"
    elif first:
        mechanism = "other_status"
    else:
        mechanism = "purchase_terms" if buy_changes else "none"
    return dict(first=first, different_reviews=len(difference), first_full_status=status_d,
                first_reset_status=status_r, first_full_pick=pick_d, first_reset_pick=pick_r,
                first_buy_change=buy_changes[0] if buy_changes else "", mechanism=mechanism,
                different_buys=len(buy_changes), used_only=metadata, first_full_used=used_d,
                first_reset_used=used_r, agreements=len(clock)-len(difference),
                later_agreements=sum(d > first and left[d][:2] == right[d][:2] for d in clock) if first else 0,
                last=difference[-1] if difference else "", blockers=blocks)


def analyze(cases):
    result = {}
    for rule in sorted({k[0] for k in cases}):
        reviews = _load(rule)
        for feed in ("kucoin", "binance"):
            for micro in ("0", "200"):
                result["|".join((rule, feed, micro))] = _compare(
                    rule, reviews["full", feed, micro], reviews["restart", feed, micro],
                    cases[rule, "full", feed, micro], cases[rule, "restart", feed, micro])
    return result
