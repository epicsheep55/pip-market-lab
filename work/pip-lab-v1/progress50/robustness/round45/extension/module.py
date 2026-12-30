"""Count connected full-history ZEC holding intervals without pooling cash flows."""
from datetime import datetime, timedelta
from decimal import Decimal


HOUR = timedelta(hours=1)
START = datetime(2025, 8, 1)
END = datetime(2026, 12, 1)
FEEDS = ("kucoin", "binance")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def hour(text):
    t = datetime.fromisoformat(text).replace(tzinfo=None)
    require(t.minute == 0 and stamp(t) == text, "invalid UTC hour")
    return t


def exposure(row):
    start, exit_time = hour(row["entry"]), hour(row["exit"])
    require(START <= start <= exit_time < END, "outside full calendar")
    require(row["reason"] in ("time", "stop", "early"), "unknown exit type")
    end = exit_time + HOUR if row["reason"] == "stop" else exit_time
    require(start < end <= END, "empty exposure")
    credit, debit, net = (Decimal(row[k]) for k in ("credit", "debit", "net"))
    require(all(x.is_finite() for x in (credit, debit, net))
            and credit > 0 and debit > 0 and credit - debit == net, "unresolved net")
    return start, end, net > 0


def summarize(rows):
    # Within a component, a long holding can link several shorter ones.
    # Sort by entry and retain the furthest end, even for nested intervals.
    blocks = []
    for begin, end, feed in sorted(rows):
        if not blocks or begin >= blocks[-1][1]:
            blocks.append([begin, end, set(), set(), 0])
        block = blocks[-1]
        block[1] = max(block[1], end)
        block[2].add(begin)
        block[3].add((feed, begin))
        block[4] += 1
    spans = [dict(start=stamp(a), end=stamp(b), entries=len(starts),
                  feed_entries=len(by_feed), records=n)
             for a, b, starts, by_feed, n in blocks]
    touches = sum(left[1] == right[0] for left, right in zip(blocks, blocks[1:]))
    # Use a second sweep for the alternative inclusive-endpoint convention.
    with_touch = 0
    latest = None
    for begin, end in sorted({(a, b) for a, b, _ in rows}):
        if latest is None or begin > latest:
            with_touch += 1
        latest = end if latest is None else max(latest, end)
    require(with_touch == len(spans) - touches, "endpoint accounting disagreement")
    require(sum(b["records"] for b in spans) == len(rows), "lost sale records")
    return dict(components=len(spans), touches=touches, with_touch=with_touch,
                largest_entries=max((s["entries"] for s in spans), default=0),
                largest_feed_entries=max((s["feed_entries"] for s in spans), default=0),
                records=len(rows), entries=len({r[0] for r in rows}),
                distinct_intervals=len({(a, b) for a, b, _ in rows}), spans=spans)


def analyze(cases):
    groups = {k: {"all": [], "wins": []} for k in (*FEEDS, "combined")}
    for (_, window, feed, _), records in cases.items():
        require(window in ("full", "restart") and feed in FEEDS, "unknown window or feed")
        if window != "full":
            continue
        for row in records:
            if row["symbol"] != "ZEC":
                continue
            start, end, winner = exposure(row)
            for panel in (feed, "combined"):
                groups[panel]["all"].append((start, end, feed))
                if winner:
                    groups[panel]["wins"].append((start, end, feed))
    return {panel: {k: summarize(rows) for k, rows in subsets.items()}
            for panel, subsets in groups.items()}
