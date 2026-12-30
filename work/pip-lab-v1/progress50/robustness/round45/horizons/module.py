"""Counts of recorded sales at progressively coarser event definitions."""
from decimal import Decimal
from fractions import Fraction
from itertools import product

RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
WINDOWS = ("full", "restart")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")


def classify(row):
    credit, debit, net = (Fraction(Decimal(row[k])) for k in ("credit", "debit", "net"))
    if credit - debit != net:
        raise ValueError("Recorded net differs from credit minus debit")
    return (net > 0) - (net < 0)


def census(items, signs):
    endpoints = set(items)
    entries = {(feed, coin, entry) for feed, coin, entry, _ in endpoints}
    simultaneous = {(coin, entry) for _, coin, entry in entries}
    days = {entry[:10] for _, entry in simultaneous}
    coin_days = {(coin, entry[:10]) for coin, entry in simultaneous}
    return dict(n=len(items), endpoints=len(endpoints), entries=len(entries),
                simultaneous=len(simultaneous), days=len(days), coin_days=len(coin_days),
                both_feeds=len(entries) - len(simultaneous),
                mixed_sign_endpoints=sum({-1, 1} <= signs[key] for key in endpoints),
                mixed_win_endpoints=sum(1 in signs[key] and len(signs[key]) > 1 for key in endpoints))


def subset(records):
    signs = {}
    for key, sign in records:
        signs.setdefault(key, set()).add(sign)
    result = {}
    for label, zec in (("all", False), ("zec", True)):
        items = [(key, sign) for key, sign in records if not zec or key[1] == "ZEC"]
        result[label] = census([key for key, _ in items], signs)
        wins = [key for key, sign in items if sign > 0]
        winning = census(wins, {key: {1} for key in wins})
        winning["also_lost_endpoints"] = result[label]["mixed_sign_endpoints"]
        winning["also_nonwinning_endpoints"] = result[label]["mixed_win_endpoints"]
        result["zec_wins" if zec else "wins"] = winning
    return result


def analyze(cases):
    expected = tuple(product(RULES, WINDOWS, FEEDS, FEES))
    if set(cases) != set(expected):
        raise ValueError("Expected the 72 supplied accounts, including empty accounts")
    records = {w: [] for w in WINDOWS}
    for case in expected:
        _, window, feed, _ = case
        previous = ""
        for row in cases[case]:
            coin, entry, exit_time = row["symbol"], row["entry"], row["exit"]
            if not coin or not previous < entry <= exit_time:
                raise ValueError("Missing, duplicate or unordered sale")
            previous = entry
            records[window].append(((feed, coin, entry, exit_time), classify(row)))
    records["combined"] = records["full"] + records["restart"]
    return {w: subset(rows) for w, rows in records.items()}
