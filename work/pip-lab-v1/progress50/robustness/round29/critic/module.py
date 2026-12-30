"""Independent fixed-size interval ceilings. Inputs are already eligible daily appointments."""
from bisect import bisect_right
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation


def _number(text):
    try:
        value = Decimal(str(text))
    except (TypeError, InvalidOperation) as error:
        raise ValueError("Missing settlement amount") from error
    if not value.is_finite():
        raise ValueError("Nonfinite settlement amount")
    return value


def _units(value, scale):
    a, b = value.as_integer_ratio()
    result, remainder = divmod(a * scale, b)
    if remainder:
        raise ValueError("Inexact monetary conversion")
    return result


def _dollars(value, places):
    if value is None:
        return None
    whole, part = divmod(abs(value), 10**places)
    return ("-" if value < 0 else "") + f"{whole}.{part:0{places}d}"


def _time(text):
    t = datetime.fromisoformat(text)
    if t.utcoffset() != timedelta(0) or t.minute or t.second or t.microsecond:
        raise ValueError("Expected an exact UTC hour")
    return t


def _prepare(rows):
    # Extend the integer scale if any supplied settlement has more than 12 places.
    prepared = []
    places = 12
    for row in rows:
        begin, entry, end = (_time(row[key]) for key in ("decision", "entry", "exit"))
        if entry != begin + timedelta(hours=1) or not entry <= end <= entry + timedelta(hours=24):
            raise ValueError("Invalid daily interval")
        if not row["symbol"]:
            raise ValueError("Missing asset")
        cash = tuple(_number(row[key]) for key in ("debit", "credit", "net"))
        if not (0 < cash[0] <= Decimal("0.62") and cash[1] > 0):
            raise ValueError("Invalid capped payment or unavailable proceeds")
        places = max(places, *(-x.as_tuple().exponent for x in cash))
        prepared.append((begin, end, row["symbol"], cash))
    scale = 10**places
    result = []
    for begin, end, symbol, cash in prepared:
        debit, credit, stated = (_units(v, scale) for v in cash)
        gain = credit - debit
        if gain != stated:
            raise ValueError("Credit less debit disagrees with reported net")
        result.append((begin, end, symbol, gain))
    return sorted(result), places


def _ceiling(items, minimum):
    """Return unrestricted gain, minimum-count gain, and maximum compatible count."""
    # Earliest finish maximizes count for fixed appointments, regardless of gains.
    count, previous = 0, None
    for start, end, _, _ in sorted(items, key=lambda row: row[1]):
        if previous is None or start > previous:
            count += 1
            previous = end

    starts = [r[0] for r in items]
    following = [bisect_right(starts, r[1]) for r in items]
    n = len(items)
    suffix = [0] * (n+1)
    for i in range(n-1, -1, -1):
        suffix[i] = max(suffix[i+1], items[i][3] + suffix[following[i]])
    unlimited = suffix[0]
    if minimum is None or count < minimum:
        return unlimited, None, count
    # The zero-requirement suffix above already optimizes optional further sales.
    # Each new layer requires one additional acceptance, allowing necessary losses.
    for _ in range(minimum):
        current = [None] * (n+1)
        for i in range(n-1, -1, -1):
            skip = current[i+1]
            future = suffix[following[i]]
            if future is None:
                current[i] = skip
            else:
                take = items[i][3] + future
                current[i] = take if skip is None else max(take, skip)
        suffix = current
    return unlimited, suffix[0], count


def analyze(eligible):
    out = {}
    for case, rows in eligible.items():
        window, feed, micro = case
        if window not in ("full", "restart"):
            raise ValueError("Unexpected history")
        items, places = _prepare(rows)
        required = 100 if window == "full" else None
        best, constrained, count = _ceiling(items, required)
        non_zec = [item for item in items if item[2] != "ZEC"]
        alt, alt_constrained, alt_count = _ceiling(non_zec, required)
        out["|".join((window, feed, micro))] = {
            "net": _dollars(best, places), "no_zec": _dollars(alt, places),
            "net100": _dollars(constrained, places), "no_zec100": _dollars(alt_constrained, places),
            "count": count, "count_no_zec": alt_count,
        }
    return out
