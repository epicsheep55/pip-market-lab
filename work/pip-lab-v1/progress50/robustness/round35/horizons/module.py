"""Check repeat appointments without using account balances or pricing."""
from collections import Counter
from decimal import Decimal
from itertools import product

RESTART = "2026-08-01T00:00Z"
HOURS = (1, 4, 12, 24)
WINDOWS = ("full", "restart")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")


def number(value):
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("Nonfinite term")
    return result


def sale(row):
    if not row["exit"] or not row["reason"]:
        raise ValueError("Incomplete sale")
    return (row["exit"], row["reason"],
            *(number(row[k]) for k in ("sell", "credit", "net", "gross")))


def terms(row):
    if set(row["marks"]) != set(HOURS):
        raise ValueError("Expected all four interim and final marks")
    original = (number(row["buy"]), number(row["debit"]), sale(row),
                number(row["cap"]) if "cap" in row else None, row.get("extended"))
    return original, tuple(sale(row["marks"][h]) for h in HOURS)


def overlap(a, b):
    common = a.keys() & b.keys()
    return dict(first=len(a), second=len(b), shared=len(common),
                first_only=len(a) - len(common), second_only=len(b) - len(common),
                same_entry=sum(a[k][0] == b[k][0] for k in common),
                same_entry_units=sum(a[k] == b[k] for k in common))


def summary(books):
    freq = Counter(key for book in books for key in book)
    rows = sum(freq.values())
    return dict(rows=rows, distinct=len(freq), repeated=rows - len(freq),
                dates=len({t[:10] for t, _ in freq}),
                multiplicity={str(n): c for n, c in sorted(Counter(freq.values()).items())})


def analyze(cases):
    keys = tuple(product(WINDOWS, FEEDS, FEES))
    if set(cases) != set(keys):
        raise ValueError("Expected eight matched daily ledgers")
    books, lots = {}, {}
    for case in keys:
        window, feed, micro = case
        book, seen = {}, set()
        for row in cases[case]:
            if any(row.get(k, v) != v for k, v in (("window", window), ("signal", feed),
                    ("execution", feed), ("mode", "daily"), ("micro", micro))):
                raise ValueError("Wrong daily ledger")
            d, coin = row["decision"], row["symbol"]
            if not coin or d in seen or (window == "restart" and d < RESTART):
                raise ValueError("Invalid or duplicate decision")
            seen.add(d)
            units = number(row["units"])
            if units <= 0 or not d < row["entry"] <= row["exit"]:
                raise ValueError("Invalid lot or dates")
            book[d, coin] = row["entry"], units
            key = feed, micro, d, coin, row["entry"], units
            original, marks = terms(row)
            if key in lots:
                old, previous_marks = lots[key]
                if original != old:
                    raise ValueError("Repeated lot has different original terms")
                if marks != previous_marks:
                    raise ValueError("Repeated lot has different horizon marks")
            else:
                lots[key] = original, marks
        if not book:
            raise ValueError("Missing sales")
        books[case] = book

    fees, starts = [], []
    for w, f in product(WINDOWS, FEEDS):
        fees.append(dict(window=w, feed=f, **overlap(books[w, f, "0"], books[w, f, "200"])))
    for f, m in product(FEEDS, FEES):
        tail = {k: v for k, v in books["full", f, m].items() if k[0] >= RESTART}
        carry = sum(r["entry"] < RESTART <= r["exit"] for r in cases["full", f, m])
        starts.append(dict(feed=f, micro=m, carried=carry,
                           **overlap(tail, books["restart", f, m])))
    overall = summary(books.values())
    repeats = overall["rows"] - len(lots)
    if repeats != sum(c["same_entry_units"] for c in starts):
        raise ValueError("Repeat count disagreement")
    return dict(**overall, fresh=0, unique_lots=len(lots), repeated_lots=repeats,
                matched_marks=repeats * len(HOURS), across_fees=fees, across_restarts=starts,
                by_window={w: summary([books[w, f, m] for f, m in product(FEEDS, FEES)])
                           for w in WINDOWS})
