"""Exact pre-funding totals and worst pre-purchase cumulative net. No sampling."""
from datetime import datetime, timedelta
from decimal import Decimal

UNIT = 10**12


def amount(value):
    n, d = Decimal(str(value)).as_integer_ratio()
    scaled, remainder = divmod(n * UNIT, d)
    if remainder:
        raise ValueError("Not an integer number of trillionths")
    return scaled


def stamp(text):
    t = datetime.fromisoformat(text)
    if t.utcoffset() != timedelta(0):
        raise ValueError("Expected UTC")
    return t


def analyze(rows, selected, design):
    if design not in ("count", "ordered"):
        raise ValueError("Unknown design")
    starts, ends, labels, gains = [], [], [], []
    for row in rows:
        start, end = stamp(row["decision"]), stamp(row["exit"])
        if (starts and start <= starts[-1]) or end <= start or row.get("status", "ok") != "ok":
            raise ValueError("Invalid appointment order or status")
        gain = amount(row["net"])
        if "credit" in row or "debit" in row:
            if amount(row["credit"]) - amount(row["debit"]) != gain:
                raise ValueError("Net mismatch")
        starts.append(start)
        ends.append(end)
        labels.append((start.year, start.month, row["symbol"]))
        gains.append(gain)
    if not selected:
        return {"total": 1, "sum_net": 0, "min_pre": 0}

    # Each endpoint stores count, sum of terminal gains, smallest terminal
    # gain, and smallest cumulative gain just before any accepted purchase.
    n = len(rows)
    by_end = sorted(range(n), key=ends.__getitem__)
    prior = [None] * n
    for slot, pick in enumerate(selected):
        start = stamp(pick["decision"])
        wanted = start.year, start.month, pick["symbol"]
        current = [None] * n
        next_end = ways = total = 0
        low = before = None
        for i, decision in enumerate(starts):
            while next_end < n and ends[by_end[next_end]] < decision:
                state = prior[by_end[next_end]]
                next_end += 1
                if state is not None:
                    c, s, tail, pre = state
                    ways += c
                    total += s
                    low = tail if low is None else min(low, tail)
                    before = pre if before is None else min(before, pre)
            if design == "ordered" and labels[i] != wanted:
                continue
            if slot == 0:
                current[i] = (1, gains[i], gains[i], 0)
            elif ways:
                current[i] = (ways, total + ways * gains[i], low + gains[i], min(before, low))
        prior = current
    # A prefix unable to reach the target length cannot affect the minimum.
    completed = [s for s in prior if s is not None]
    if not completed:
        raise ValueError("No compatible schedules")
    return {"total": sum(s[0] for s in completed), "sum_net": sum(s[1] for s in completed),
            "min_pre": min(s[3] for s in completed)}
