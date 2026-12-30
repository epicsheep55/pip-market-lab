"""UTC exposure counts from the four supplied full ledgers."""
from datetime import datetime, timedelta, timezone
from itertools import product

HOUR = timedelta(hours=1)
EDGES = tuple(datetime(2025 + (7 + i) // 12, (7 + i) % 12 + 1, 1, tzinfo=timezone.utc)
              for i in range(17))
CASES = tuple(product(("kucoin", "binance"), ("0", "200")))


def hour(text):
    stamp = datetime.fromisoformat(text)
    if stamp.utcoffset() != timedelta(0) or stamp.minute or stamp.second or stamp.microsecond:
        raise ValueError("Expected an exact UTC hour")
    return stamp


def windows(rows):
    held, without_stop, buys, sales, spans = set(), set(), set(), set(), []
    for r in rows:
        if r.get("window", "full") != "full" or r["reason"] not in ("stop", "time"):
            raise ValueError("Expected full recorded time or stop sales")
        entry, exit_time = hour(r["entry"]), hour(r["exit"])
        stop = r["reason"] == "stop"
        end = exit_time + HOUR if stop else exit_time
        if not (EDGES[0] <= entry < end <= EDGES[-1] and exit_time < EDGES[-1]):
            raise ValueError("Invalid or incomplete holding")
        if spans and entry < spans[-1][2]:
            raise ValueError("Overlapping or unordered holdings")
        spans.append((entry, exit_time, end))
        buys.add(entry.date())
        sales.add(exit_time.date())
        for i in range((end - entry) // HOUR):
            t = entry + HOUR * i
            held.add(t)
            if t < exit_time:
                without_stop.add(t.date())

    result = {}
    for left, right in zip(EDGES, EDGES[4:]):
        days = (right - left).days
        occupied = [t for t in held if left <= t < right]
        duration = sum(max(0, (min(right, end) - max(left, start)) // HOUR)
                       for start, _, end in spans)
        if duration != len(occupied):
            raise ValueError("Held hours disagree with clipped intervals")
        def absent(dates):
            return days - sum(left.date() <= day < right.date() for day in dates)
        result[left.strftime("%Y-%m")] = dict(
            vacant_days=days - len({t.date() for t in occupied}),
            vacant_ex_stop=absent(without_stop),
            no_buy_days=absent(buys), no_sale_days=absent(sales),
            held_hours=duration,
            carry_in=sum(start < left <= sale for start, sale, _ in spans),
            carry_out=sum(start < right <= sale for start, sale, _ in spans))
    return result


def analyze(cases):
    if set(cases) != set(CASES):
        raise ValueError("Expected four full price-feed and charge cases")
    return {"|".join(key): windows(cases[key]) for key in CASES}
