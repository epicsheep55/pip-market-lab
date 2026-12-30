"""Count reused clocks and compare per-decision delay on matched fee cohorts."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from itertools import product

WINDOWS = ("full", "restart")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
RESTART = "2026-08-01T00:00Z"
PRICES = ("c2", "c1", "o0", "c0", "o1")


def positive(x):
    n = Decimal(str(x))
    if not n.is_finite() or n <= 0:
        raise ValueError("Missing or invalid price or units")
    return n


def mean(book, keys):
    if not keys:
        return None
    return sum((book[k][0] for k in keys), Fraction(0)) / len(keys)


def bps(value):
    return None if value is None else float(value * 10000)


def change(original, matched):
    if original is None or matched is None:
        return None
    return (original > 0) - (original < 0) != (matched > 0) - (matched < 0)


def compare(a, b, subset):
    left, right = a.keys() & subset, b.keys() & subset
    common = left & right
    m0, m200 = mean(a, left), mean(b, right)
    shared = mean(a, common)
    if shared != mean(b, common):
        raise ValueError("Common delay means disagree")
    return dict(count_0=len(left), count_200=len(right), shared=len(common),
                changed_units=sum(a[k][1] != b[k][1] for k in common),
                mean_0_bps=bps(m0), mean_200_bps=bps(m200), common_mean_bps=bps(shared),
                sign_change_0=change(m0, shared), sign_change_200=change(m200, shared))


def analyze(cases):
    expected = tuple(product(WINDOWS, FEEDS, FEES))
    if set(cases) != set(expected):
        raise ValueError("Expected eight daily cases")
    clocks, lots, books, counts = {}, {}, {}, Counter()
    for w, feed, fee in expected:
        book, seen = {}, set()
        for r in cases[w, feed, fee]:
            if any(r.get(name, v) != v for name, v in (("window", w), ("signal", feed),
                    ("execution", feed), ("micro", fee), ("mode", "daily"))):
                raise ValueError("Sale filed under the wrong case")
            t, coin = r["decision"], r["symbol"]
            start = RESTART if w == "restart" else "2025-08-01T00:00Z"
            if not coin or t in seen or not start <= t < "2026-12-01T00:00Z":
                raise ValueError("Duplicate decision or invalid window")
            seen.add(t)
            d = datetime.fromisoformat(t)
            if (not t.endswith("Z") or d.hour % 6 or d.minute or d.second or d.microsecond
                    or datetime.fromisoformat(r["entry"]) != d + timedelta(hours=1)):
                raise ValueError("Invalid decision or entry hour")
            p = tuple(positive(r[name]) for name in PRICES)
            key = feed, t, coin
            if clocks.setdefault(key, p) != p:
                raise ValueError("Five timing prices disagree on a repeated feed decision")
            counts[key] += 1
            units = positive(r["units"])
            lot = (*key, fee, r["entry"], units)
            marks = r["marks"]
            if set(marks) != {1, 4, 12, 24} or not all(marks.values()):
                raise ValueError("Missing frozen mark")
            terms = (positive(r["buy"]), positive(r["debit"]), marks)
            if lots.setdefault(lot, terms) != terms:
                raise ValueError("Repeated lot has different terms or frozen marks")
            book[t, coin] = Fraction(p[4]) / Fraction(p[1]) - 1, units
        if not book:
            raise ValueError("No daily sales")
        books[w, feed, fee] = book

    fees, starts, changes = [], [], []
    for w, feed in product(WINDOWS, FEEDS):
        a, b = books[w, feed, "0"], books[w, feed, "200"]
        union = a.keys() | b.keys()
        zec = {k for k in union if k[1] == "ZEC"}
        groups = {"all": union, "zec": zec, "other": union - zec}
        stats = {name: compare(a, b, keys) for name, keys in groups.items()}
        for name, result in stats.items():
            for m in FEES:
                if result["sign_change_" + m]:
                    changes.append(dict(window=w, feed=feed, group=name, micro=m))
        fees.append(dict(window=w, feed=feed, **stats["all"], zec=stats["zec"],
                         other=stats["other"], only_0=sorted(t + " " + c for t, c in a.keys() - b.keys()),
                         only_200=sorted(t + " " + c for t, c in b.keys() - a.keys())))
    for feed, fee in product(FEEDS, FEES):
        tail = {k: v for k, v in books["full", feed, fee].items() if k[0] >= RESTART}
        restart = books["restart", feed, fee]
        overlap = tail.keys() & restart.keys()
        starts.append(dict(feed=feed, micro=fee, tail=len(tail), restart=len(restart),
                           shared=len(overlap), same_units=sum(tail[k][1] == restart[k][1] for k in overlap)))
    n = sum(counts.values())
    return dict(rows=n, unique=len(clocks), distinct=len({(t, c) for _, t, c in clocks}),
                fresh=0, unique_lots=len(lots), repeated_lots=n - len(lots),
                repeated_delays=n - len(clocks),
                multiplicity={str(k): v for k, v in sorted(Counter(counts.values()).items())},
                across_fees=fees, across_restarts=starts, sign_changes=changes)
