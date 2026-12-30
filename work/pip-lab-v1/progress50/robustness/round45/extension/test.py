"""Synthetic interval examples. No source ledgers needed."""
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import combinations
from pathlib import Path
import json
import runpy


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze = m["analyze"]


def label(h):
    return (datetime(2025, 8, 1) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00Z")


def sale(a, b, net=".01", reason="time", symbol="ZEC"):
    return dict(symbol=symbol, entry=label(a), exit=label(b), reason=reason,
                credit=str(Decimal(".5") + Decimal(net)), debit=".5", net=net)


def connected(intervals, inclusive):
    left = set(intervals)
    count = 0
    while left:
        stack = [left.pop()]
        count += 1
        while stack:
            a, b = stack.pop()
            for c, d in list(left):
                intersection = min(b, d) - max(a, c)
                if intersection > 0 or (inclusive and intersection == 0):
                    left.remove((c, d))
                    stack.append((c, d))
    return count


def run():
    cases = {
        ("daily", "full", "kucoin", "0"): [sale(1, 25), sale(31, 55), sale(61, 61, reason="stop")],
        ("r25", "full", "kucoin", "200"): [sale(1, 25), sale(43, 67, symbol="ETH")],
        ("r35", "full", "kucoin", "0"): [sale(7, 14, reason="early"), sale(55, 60, reason="stop")],
        ("r27", "full", "kucoin", "0"): [sale(13, 37, net="-.01")],
        ("daily", "full", "binance", "0"): [sale(1, 25), sale(49, 73, net="0")],
        ("daily", "restart", "binance", "0"): [sale(99, 123)],
    }
    result = analyze(cases)
    json.dumps(result, allow_nan=False)
    all_k, wins_k = result["kucoin"]["all"], result["kucoin"]["wins"]
    assert (all_k["records"], all_k["entries"], all_k["distinct_intervals"]) == (7, 6, 6)
    assert (all_k["components"], all_k["touches"], all_k["with_touch"]) == (3, 2, 1)
    assert all_k["largest_entries"] == 4 and all_k["spans"][0]["end"] == label(55)
    assert all_k["spans"][-1]["end"] == label(62)
    assert (wins_k["components"], wins_k["touches"], wins_k["with_touch"]) == (4, 2, 2)
    assert result["binance"]["wins"]["records"] == 1
    combined = result["combined"]["all"]
    assert (combined["components"], combined["touches"], combined["with_touch"]) == (1, 0, 1)
    assert combined["largest_entries"] == 7 and combined["largest_feed_entries"] == 8
    assert result["combined"]["wins"]["components"] == wins_k["components"]
    assert analyze({})["combined"]["all"]["spans"] == []
    rejected = 0
    for bad in (sale(25, 1), sale(1, 1), sale(1, 25, reason="missing"),
                dict(sale(1, 25), entry="2025-08-01T01:30Z"), dict(sale(1, 25), net=".1")):
        try:
            m["exposure"](bad)
        except ValueError:
            rejected += 1
    assert rejected == 5
    print("Nested, repeated, bridging and touching exposures checked. Five invalid rows rejected.")
    possible = list(combinations(range(5), 2))
    examined = 0
    for size in range(len(possible) + 1):
        for intervals in combinations(possible, size):
            raw = [(m["hour"](label(a)), m["hour"](label(b)), "binance") for a, b in intervals]
            report = m["summarize"](raw)
            assert report["components"] == connected(intervals, False)
            assert report["with_touch"] == connected(intervals, True)
            examined += 1
    print(examined, "interval subsets agreed with independent graph traversal")


if __name__ == "__main__":
    run()
