"""Synthetic full calendars, including a stop exactly at a review hour."""
import json
from itertools import product

from module import CHARGES, END, FEEDS, HOUR, START, analyze, schedule, utc


def fixture():
    anchor = START["restart"]
    items, reviews = [], []
    # Each offset has the opportunity result, exit offset, then full and restart review states.
    events = {
        -6: ("ok", 0, "bought", None),
        0: ("ok", 6, "busy", "bought"),
        6: ("ok", 30, "bought", "busy"),
        12: ("close", None, "busy", "close"),
        18: ("open", None, "busy", "open"),
        24: ("ok", 25, "busy", "bought"),
        36: ("close", None, "close", "close"),
        42: ("open", None, "open", "open"),
        48: ("ok", 73, "bought", "bought"),
    }
    for feed, micro in product(FEEDS, CHARGES):
        for offset, (status, end, _, _) in events.items():
            t = anchor + offset * HOUR
            row = dict(feed=feed, micro=micro, decision=utc(t), symbol="BTC", status=status)
            if status == "ok":
                row.update(entry=utc(t + HOUR), exit=utc(anchor + end * HOUR))
            items.append(row)
        for window, start in START.items():
            for t, when in schedule(start):
                offset = (t - anchor) // HOUR
                status = "late" if t == END - 6 * HOUR else "blank"
                if offset in events:
                    status = events[offset][2 if window == "full" else 3]
                reviews.append(dict(window=window, signal=feed, execution=feed, micro=micro,
                                    mode="daily", decision=when, status=status,
                                    symbol="" if status == "blank" else "BTC"))
    reviews += [dict(reviews[0], mode="continuation"), dict(reviews[0], execution="binance")]
    return items, reviews


def run():
    items, reviews = fixture()
    results = analyze(items, reviews)
    json.dumps(results, allow_nan=False)
    assert len(results) == 8
    for case, result in results.items():
        full = case.startswith("full|")
        expected = dict(reviews=1948 if full else 488, missing=0, blank=1938 if full else 479,
                        too_late=1, opportunities=9 if full else 8, eligible=5 if full else 4,
                        bought=3, refused_close=1 if full else 2, refused_open=1 if full else 2,
                        blocked=4 if full else 1, blocked_eligible=2 if full else 1,
                        blocked_close=int(full), blocked_open=int(full))
        assert result == expected, (case, result)
    print("8 synthetic cases reconciled")
    failures = 0

    def reject(items, reviews):
        nonlocal failures
        try:
            analyze(items, reviews)
        except ValueError:
            failures += 1
        else:
            raise AssertionError("bad input accepted")

    reject(items[1:], reviews)
    reject(items + items[:1], reviews)
    reject(items, reviews[1:])
    reject(items, reviews + reviews[:1])
    reject(items, [dict(reviews[0], decision="2025-08-01T01:00Z")] + reviews[1:])
    reject(items, [dict(reviews[0], status="missing")] + reviews[1:])
    reject(items + [dict(items[0], decision=utc(END - 6 * HOUR))], reviews)
    reject(items + [dict(items[0], decision=utc(END))], reviews)
    for index, changes in (
        (0, dict(status="missing")), (0, dict(status="close")), (0, dict(symbol="ETH")),
        (0, dict(entry="")), (0, dict(exit="")), (0, dict(exit=utc(START["restart"] - HOUR))),
        (1, dict(exit=utc(START["restart"] + 26 * HOUR))),
        (3, dict(status="open")), (4, dict(status="close")),
    ):
        changed = items.copy()
        changed[index] = dict(changed[index], **changes)
        reject(changed, reviews)
    print(f"{failures} malformed inputs rejected")


if __name__ == "__main__":
    run()
