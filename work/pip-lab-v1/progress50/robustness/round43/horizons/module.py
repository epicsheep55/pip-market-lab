"""Reuse of funded ledger observations. No market input or schedule changes."""
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import product

RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41")
WINDOWS = ("full", "restart")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
START = "2026-08-01T00:00Z"
TERMS = ("units", "buy", "sell", "debit", "credit", "net", "gross")


def amount(text):
    value = Decimal(text)
    if not value.is_finite():
        raise ValueError("Nonfinite sale amount")
    return value


def identities(feed, fee, sale):
    # Neither an account label nor its running balance identifies a sale.
    event = sale["decision"], sale["symbol"], sale["entry"]
    if not all(event) or not sale["reason"] or not event[0] < event[2] <= sale["exit"]:
        raise ValueError("Incomplete or inconsistent sale clock")
    exact = (feed, fee, *event, sale["exit"], sale["reason"],
             *(amount(sale[k]) for k in TERMS))
    return event, exact


def distribution(counter):
    return {str(n): keys for n, keys in sorted(Counter(counter.values()).items())}


def analyze(cases):
    keys = tuple(product(RULES, WINDOWS, FEEDS, FEES))
    if set(cases) != set(keys):
        raise ValueError("Expected 64 supplied accounts, including verified empty ones")
    books = {}
    raw, exact = Counter(), Counter()
    capped, feed_events, endpoints = set(), set(), set()
    dimensions = {label: defaultdict(set) for label in ("rule", "window", "feed", "fee")}
    exact_rules = defaultdict(set)
    for key in keys:
        rule, window, feed, fee = key
        book = {}
        previous = ""
        for sale in cases[key]:
            event, trade = identities(feed, fee, sale)
            if event[0] <= previous or (window == "restart" and event[0] < START):
                raise ValueError("Duplicate, unordered or out-of-window decision")
            previous = event[0]
            book[event] = trade
            raw[event] += 1
            exact[trade] += 1
            capped.add((trade, amount(sale["cap"])))
            feed_events.add((feed, event))
            endpoints.add((event, sale["exit"], sale["reason"]))
            exact_rules[trade].add(rule)
            for label, value in zip(dimensions, key, strict=True):
                dimensions[label][event].add(value)
        books[key] = book

    by_restart = {}
    for rule, feed, fee in product(RULES, FEEDS, FEES):
        full = books[rule, "full", feed, fee]
        key = rule, "restart", feed, fee
        restart = books[key]
        tail = {event for event in full if event[0] >= START}
        shared = tail & restart.keys()
        same = sum(full[k] == restart[k] for k in shared)
        by_restart["|".join(key)] = dict(
            rows=len(restart), full_tail=len(tail), shared=len(shared), exact=same,
            changed_terms=len(shared) - same, restart_only=len(restart) - len(shared),
            full_only=len(tail) - len(shared),
            carried=sum(r["entry"] < START <= r["exit"] for r in cases[rule, "full", feed, fee]))

    fee_comparison = {}
    for rule, window, feed in product(RULES, WINDOWS, FEEDS):
        a, b = (books[rule, window, feed, x] for x in FEES)
        common = a.keys() & b.keys()
        fee_comparison["|".join((rule, window, feed))] = dict(
            base=len(a), extra=len(b), shared=len(common), union=len(a.keys() | b.keys()))

    rules_comparison = {}
    for window, feed, fee in product(WINDOWS, FEEDS, FEES):
        group = [books[r, window, feed, fee] for r in RULES]
        events = Counter(event for book in group for event in book)
        trades = Counter(t for book in group for t in book.values())
        rules_comparison["|".join((window, feed, fee))] = dict(
            rows=sum(events.values()), raw_unique=len(events), exact_unique=len(trades),
            raw_shared=sum(n > 1 for n in events.values()),
            exact_shared=sum(n > 1 for n in trades.values()))

    return dict(rows=sum(raw.values()), exact_unique=len(exact), raw_unique=len(raw),
                restart_rows=sum(r["rows"] for r in by_restart.values()),
                repeated_restart=sum(r["exact"] for r in by_restart.values()),
                by_restart=by_restart, cap_sensitive_unique=len(capped),
                feed_raw_unique=len(feed_events), endpoint_unique=len(endpoints),
                raw_shared={label: sum(len(v) > 1 for v in by_event.values())
                            for label, by_event in dimensions.items()},
                exact_shared_rules=sum(len(v) > 1 for v in exact_rules.values()),
                raw_multiplicity=distribution(raw), exact_multiplicity=distribution(exact),
                across_fees=fee_comparison, across_rules=rules_comparison, fresh=0)
