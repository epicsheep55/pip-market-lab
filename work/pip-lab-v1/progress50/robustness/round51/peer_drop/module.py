"""Necessary counts of shared UTC entry dates, without searching for witnesses."""
from collections import defaultdict
from fractions import Fraction as F


def _days(rows):
    days = defaultdict(F)
    for row in rows:
        amount = F(row["credit"]) - F(row["debit"])
        if F(row["net"]) != amount:
            raise ValueError("Invalid recorded net")
        day = row["entry"][:10]
        if len(day) != 10 or not row["entry"].endswith("Z"):
            raise ValueError("Missing UTC entry date")
        # Retain flat and negative dates for the common-purchase universe.
        days[day] += amount
    return dict(days)


def _threshold(scores, target):
    if target <= 0:
        return 0
    cumulative = F(0)
    for count, day in enumerate(sorted(scores, key=lambda d: (-scores[d], d)), 1):
        cumulative += scores[day]
        if cumulative >= target:
            return count
    return None


def _bounds(books, universe):
    fractions = {date: F(0) for date in universe}
    individual = []
    for ledger in books:
        gain = sum(ledger.values(), F(0))
        if gain <= 0:
            continue
        positive = {d: ledger[d] for d in universe if ledger.get(d, 0) > 0}
        individual.append(_threshold(positive, gain))
        for day, amount in positive.items():
            fractions[day] += min(F(1), amount / gain)
    coverage = _threshold(fractions, len(individual))
    impossible = None in individual
    largest = None if impossible else max(individual, default=0)
    if not impossible and coverage is None:
        raise ValueError("Finite individual bounds must imply finite total coverage")
    return {"lower": None if impossible else max(largest, coverage),
            "individual": largest, "coverage": coverage, "impossible": impossible}


def analyze(cases):
    daily = {key: _days(rows) for key, rows in cases.items()}
    answer = {}
    for window in ("full", "restart"):
        for micro in ("0", "200", "all"):
            charges = ("0", "200") if micro == "all" else (micro,)
            books = [daily[window, feed, charge] for feed in ("kucoin", "binance") for charge in charges]
            calendars = [set(book) for book in books]
            answer[window + "|" + micro] = {
                "union": _bounds(books, set.union(*calendars)),
                "common": _bounds(books, set.intersection(*calendars))}
    return answer
