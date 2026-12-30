"""Measure reuse of eligible appointments without valuing or choosing a trade."""
from collections import Counter
from decimal import Decimal
from itertools import product


FULL = "2025-08-01T00:00Z"
RESTART = "2026-08-01T00:00Z"
END = "2026-12-01T00:00Z"
WINDOWS = ("full", "restart")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")


def index(rows, window):
    """Source times are fixed-width UTC minutes, sortable as strings."""
    by_key, decisions = {}, set()
    start = FULL if window == "full" else RESTART
    for row in rows:
        decision, coin = row["decision"], row["symbol"]
        if decision in decisions or not coin:
            raise ValueError("Repeated decision or empty coin within one cell")
        if not start <= decision < row["entry"] <= row["exit"] < END:
            raise ValueError("Invalid eligibility dates")
        net = Decimal(row["net"])
        if not net.is_finite():
            raise ValueError("Missing net")
        decisions.add(decision)
        by_key[decision, coin] = net
    if not by_key:
        raise ValueError("Missing eligible records")
    return by_key


def conflicts(rows):
    """Use the prior sale hour inclusively as the final blocked review."""
    active, touched = {}, set()
    pairs = ties = 0
    for row in sorted(rows, key=lambda r: r["decision"]):
        t = row["decision"]
        active = {prior: end for prior, end in active.items() if end >= t}
        if active:
            touched.update(active)
            touched.add(t)
        pairs += len(active)
        ties += sum(end == t for end in active.values())
        active[t] = row["exit"]
    return dict(eligible=len(rows), overlapping_pairs=pairs,
                same_hour_pairs=ties, involved=len(touched))


def overlap(first, second):
    shared = first.keys() & second.keys()
    same = sum(first[k] == second[k] for k in shared)
    return dict(first=len(first), second=len(second), shared=len(shared),
                first_only=len(first) - len(shared), second_only=len(second) - len(shared),
                same_net=same, different_net=len(shared) - same)


def reuse(groups):
    frequency = Counter(k for group in groups for k in group)
    n = sum(frequency.values())
    unique_net = len({(k, v) for group in groups for k, v in group.items()})
    return dict(rows=n, distinct=len(frequency), repeated=n - len(frequency),
                repeated_same_net=n - unique_net,
                frequency={str(i): count for i, count in sorted(Counter(frequency.values()).items())})


def analyze(eligible):
    keys = tuple(product(WINDOWS, FEEDS, FEES))
    if set(eligible) != set(keys):
        raise ValueError("Expected eight full and restart eligibility cells")
    books = {key: index(eligible[key], key[0]) for key in keys}
    cells = [dict(window=w, feed=f, micro=m, **conflicts(eligible[w, f, m]))
             for w, f, m in keys]
    pairs, across_fees, across_feeds = [], [], []
    for f, m in product(FEEDS, FEES):
        tail = {k: v for k, v in books["full", f, m].items() if k[0] >= RESTART}
        restart = books["restart", f, m]
        pairs.append(dict(feed=f, micro=m, identical=tail == restart, **overlap(tail, restart)))
    for w, f in product(WINDOWS, FEEDS):
        across_fees.append(dict(window=w, feed=f, **overlap(books[w, f, "0"], books[w, f, "200"])))
    for w, m in product(WINDOWS, FEES):
        across_feeds.append(dict(window=w, micro=m,
                                 **overlap(books[w, "kucoin", m], books[w, "binance", m])))
    by_window = {w: [books[w, f, m] for f, m in product(FEEDS, FEES)] for w in WINDOWS}
    full_ids, restart_ids = (set().union(*by_window[w]) for w in WINDOWS)
    return dict(fresh=0, checked=len(books), passed=all(p["identical"] for p in pairs),
                all_cells=reuse(books.values()), full=reuse(by_window["full"]),
                restart=reuse(by_window["restart"]), restart_only_distinct=len(restart_ids - full_ids),
                restart_shared_distinct=len(restart_ids & full_ids), tail_vs_restart=pairs,
                zero_vs_200=across_fees, kucoin_vs_binance=across_feeds, cells=cells)
