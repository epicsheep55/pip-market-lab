"""Descriptive schedule overlap only. No pricing, funding or selection."""
from collections import Counter
from decimal import Decimal
from itertools import product


def _key(row):
    return row["decision"], row["symbol"]


def analyze(rows, selected, paths):
    lookup = {_key(r): i for i, r in enumerate(rows)}
    if len(lookup) != len(rows):
        raise ValueError("Duplicate opportunity")
    actual = {lookup[_key(r)] for r in selected}
    if not actual or len(actual) != len(selected):
        raise ValueError("Empty or repeated recorded purchase")
    draws = len(paths)
    n = len(actual)
    counts = Counter(paths)
    usage = [0] * len(rows)
    low, high, exact, total = n, 0, 0, 0
    for path, multiplicity in counts.items():
        if len(path) != n:
            raise ValueError("Wrong sale count")
        prev = -1
        shared = 0
        for i in path:
            if type(i) is not int or not prev < i < len(rows):
                raise ValueError("Schedule indices must be valid and increasing")
            usage[i] += multiplicity
            shared += i in actual
            prev = i
        if shared == n:
            exact += multiplicity
        low = min(low, shared)
        high = max(high, shared)
        total += multiplicity * shared
    sum_squares = sum(x * x for x in usage)
    schedule_squares = sum(c * c for c in counts.values())
    return dict(draws=draws, purchases=n, distinct=len(counts), same=exact,
                min=low if draws else None, max=high if draws else None,
                mean=total / draws if draws else None,
                expected_overlap=sum_squares / (draws * draws) if draws else None,
                effective_schedules=(draws * draws) / schedule_squares if draws else None,
                used_entries=sum(x > 0 for x in usage),
                forced_entries=sum(x == draws for x in usage) if draws else 0,
                fresh=0)


def _summary(books):
    counts = Counter(key for b in books for key in b)
    dates = {t[:10] for t, _ in counts}
    n = sum(counts.values())
    return dict(rows=n, distinct=len(counts), repeated=n - len(counts),
                decision_dates=len(dates),
                same_net_repeats=n - len({(key, net) for b in books for key, net in b.items()}))


def _overlap(a, b):
    common = a.keys() & b.keys()
    return dict(first=len(a), second=len(b), shared=len(common),
                same_net=sum(a[k] == b[k] for k in common))


def reuse(cases):
    windows, feeds, charges = ("full", "restart"), ("kucoin", "binance"), ("0", "200")
    if set(cases) != set(product(windows, feeds, charges)):
        raise ValueError("Expected eight peer accounts")
    books = {}
    for k, rows in cases.items():
        book = {_key(row): Decimal(row["net"]) for row in rows}
        if not book or len(book) != len(rows) or not all(v.is_finite() for v in book.values()):
            raise ValueError("Invalid peer sales")
        books[k] = book
    by_window, across_fees, across_restarts = {}, [], []
    for w in windows:
        by_window[w] = _summary([books[w, f, m] for f, m in product(feeds, charges)])
        for f in feeds:
            stats = _overlap(books[w, f, "0"], books[w, f, "200"])
            across_fees.append(dict(window=w, feed=f, **stats))
    for f, m in product(feeds, charges):
        tail = {k: net for k, net in books["full", f, m].items() if k[0] >= "2026-08-01T00:00Z"}
        restart = books["restart", f, m]
        across_restarts.append(dict(feed=f, micro=m, **_overlap(tail, restart)))
    full = set().union(*(books["full", f, m] for f, m in product(feeds, charges)))
    restarted = set().union(*(books["restart", f, m] for f, m in product(feeds, charges)))
    return dict(**_summary(books.values()), by_window=by_window, across_fees=across_fees,
                across_restarts=across_restarts, restart_only=len(restarted - full), fresh=0)
