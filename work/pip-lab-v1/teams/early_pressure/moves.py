"""Hindsight comparisons never choose a pool or supply a price for the exit policy."""
from collections import Counter

FACE = 620_000
LEVELS = {"large": 62_000, "double": 620_000}


def classify(gains, entry="priced"):
    if len(gains) != 13 or any(v is not None and type(v) is not int for v in gains):
        raise ValueError("Require exactly 13 scheduled sale values or gaps")
    known = [(j, x) for j, x in enumerate(gains, 3) if x is not None]
    if entry != "priced" and known:
        raise ValueError("Gains require a priceable entry")
    peak_j, best = max(known, key=lambda pair: pair[1], default=(None, None))
    result = dict(entry=entry, prices=len(known), peak_window=peak_j, peak_change=best)
    for key, threshold in LEVELS.items():
        first = next((j for j, value in known if value >= threshold), None)
        state = "witnessed" if first is not None else ("below" if len(known) == 13 else "unknown")
        result[key] = state
        result["first_" + key] = first
    return result


def reprice(records, marks, pool_math, cut):
    if len(records) != 16 or len(marks) != 16:
        raise ValueError("Incomplete schedule")
    first = records[0][1]
    entry, lot = (pool_math.entry(first, FACE, marks[0], cut)
                  if isinstance(first, pool_math.Snapshot) else (first, 0))
    gains = [None] * 13
    if entry != "priced":
        return classify(gains, entry)
    opening = FACE + pool_math.charge(marks[0], 50_000)
    for j in range(3, 16):
        market = records[j][1]
        if isinstance(market, pool_math.Snapshot):
            status, receipt = pool_math.liquidation(market, lot, marks[j], cut)
            if status == "priced":
                gains[j - 3] = receipt - pool_math.charge(marks[j], 50_000) - opening
    return classify(gains)


def coverage(rows):
    values = list(rows)
    observed = [item["peak_change"] for item in values if item["peak_change"] is not None]
    report = dict(n=len(values), entries=sum(r["entry"] == "priced" for r in values),
                  entry_status=dict(Counter(r["entry"] for r in values)),
                  complete=sum(r["prices"] == 13 for r in values),
                  priced_windows=sum(r["prices"] for r in values), scheduled_windows=len(values)*13,
                  best=max(observed, default=None))
    for key in LEVELS:
        status = {name: sum(row[key] == name for row in values)
                  for name in ("witnessed", "below", "unknown")}
        assert sum(status.values()) == len(values)
        status["complete_witnesses"] = sum(row[key] == "witnessed" and row["prices"] == 13
                                            for row in values)
        report[key] = status
    return report


def evaluate(roster, series, marks, pool_math, cut):
    all_moves = {name: reprice(series[name], marks, pool_math, cut) for name in roster["active"]}
    eligible = roster["eligible"]
    retained = set(eligible)
    pressure = set(roster["entrants"]["pressure"])
    activity = set(roster["entrants"]["activity"])
    groups = dict(active=set(all_moves), eligible=retained, excluded=set(all_moves)-retained,
                  pressure=pressure, activity=activity, outside_pressure=retained-pressure,
                  outside_activity=retained-activity, outside_both=retained-(activity | pressure),
                  shared=pressure & activity)
    summaries = {label: coverage(all_moves[k] for k in group) for label, group in groups.items()}
    best = summaries["eligible"]["best"]
    winners, witnessed = [], []
    if best is not None:
        for activity_rank, key in enumerate(eligible, 1):
            record = all_moves[key]
            ranked = dict(activity_rank=activity_rank, pressure_rank=roster["by_pressure"].index(key)+1,
                          **record)
            if record["peak_change"] == best:
                winners.append(ranked)
            if record["large"] == "witnessed":
                witnessed.append(ranked)
    selected = {label: [dict(rank=i, **all_moves[key]) for i, key in enumerate(roster["entrants"][label], 1)]
                for label in ("pressure", "activity")}
    assert len(witnessed) == summaries["eligible"]["large"]["witnessed"]
    return dict(groups=summaries, strongest_retained=winners, witnessed=witnessed, selected=selected)
