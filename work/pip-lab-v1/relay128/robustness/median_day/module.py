"""Calendar sensitivity of fully observed rolling seven-day exit totals."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D, localcontext

START = {"full": datetime(2025, 8, 1, tzinfo=UTC), "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
LENGTH = 168


def _stamp(t):
    return t.strftime("%Y-%m-%dT%H:00Z")


def _scan(rows, first, end):
    if first.hour or end.hour or first >= end:
        raise ValueError("expected complete UTC calendar dates")
    hours = (end - first).days * 24
    values = [D(0)] * (hours + 1)
    counts = [0] * (hours + 1)
    for row in rows:
        t = datetime.fromisoformat(row["exit"])
        if _stamp(t) != row["exit"] or not first <= t < end:
            raise ValueError("misaligned or uncovered exit")
        net = D(row["credit"]) - D(row["debit"])
        if not net.is_finite() or net != D(row["net"]):
            raise ValueError("unreconciled sale")
        i = (t - first) // timedelta(hours=1) + 1
        values[i] += net
        counts[i] += 1
    for i in range(1, hours + 1):
        values[i] += values[i-1]
        counts[i] += counts[i-1]
    calendar = [(first + timedelta(days=i)).strftime("%Y-%m") for i in range(hours // 24)]
    best = {}

    def record(label, start, value, count, crossed):
        previous = best.get(label)
        if previous is None or value > previous["net"]:
            t = first + timedelta(hours=start)
            best[label] = dict(start=_stamp(t), end=_stamp(t + timedelta(hours=LENGTH)),
                               net=value, count=count, ties=1, cross_month=crossed)
        elif value == previous["net"]:
            previous["ties"] += 1

    for start in range(hours - LENGTH + 1):
        stop = start + LENGTH
        value = values[stop] - values[start]
        count = counts[stop] - counts[start]
        crossed = calendar[start // 24] != calendar[(stop - 1) // 24]
        record("hourly", start, value, count, crossed)
        if not crossed:
            record("within_month", start, value, count, crossed)
        if start % 24 == 0:
            record("midnight", start, value, count, crossed)
            if not crossed:
                record("midnight_within_month", start, value, count, crossed)
    if len(best) != 4:
        raise ValueError("insufficient complete seven-day windows")
    return best, values[-1]


def _compare(scan, cash, expected):
    hourly, midnight = scan["hourly"], scan["midnight"]
    if (hourly["net"] != D(expected["net"]) or any(hourly[k] != expected[k] for k in ("start", "end"))
            or any(hourly[k] != int(expected[k]) for k in ("count", "ties"))):
        raise ValueError("best hourly window differs from the reference")
    a = cash - hourly["net"]
    b = cash - midnight["net"]
    gap = hourly["net"] - scan["within_month"]["net"]
    midnight_gap = midnight["net"] - scan["midnight_within_month"]["net"]
    result = dict(hourly_after=format(a, "f"), midnight_after=format(b, "f"),
                  residual_changed=(a > 8) != (b > 8),
                  hourly_above_cash=a > 8, midnight_above_cash=b > 8,
                  cross_month=hourly["cross_month"], month_clipping_lost=gap > 0,
                  month_clipping_loss=format(gap, "f"),
                  midnight_month_clipping_loss=format(midnight_gap, "f"),
                  midnight_loss=format(hourly["net"] - midnight["net"], "f"))
    for label in ("midnight", "within_month", "midnight_within_month"):
        for k, v in scan[label].items():
            result[label + "_" + k] = format(v, "f") if k == "net" else v
    return result


def analyze(cases, best):
    if cases.keys() != best.keys():
        raise ValueError("calendar cases and reference windows differ")
    results = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for key, case in sorted(cases.items()):
            scan, net = _scan(case["sales"], START[key[1]], END)
            cash = D(case["cash"])
            if cash != D(8) + net:
                raise ValueError("unreconciled final cash")
            results["|".join(key)] = _compare(scan, cash, best[key])
    return results
