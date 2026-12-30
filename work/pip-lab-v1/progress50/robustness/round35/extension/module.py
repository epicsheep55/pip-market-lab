"""Check retained daily stops and measure debit exposure on the fixed cohort."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product


HORIZONS = (1, 4, 12, 24)
HOUR = timedelta(hours=1)
START = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
AMOUNTS = ("sell", "credit", "net", "gross")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def hour(stamp):
    value = datetime.fromisoformat(stamp).replace(tzinfo=None)
    require(not value.minute and value.isoformat(timespec="minutes") + "Z" == stamp,
            "noncanonical or off-hour time")
    return value


def amount(row, name):
    value = D(row[name])
    require(value.is_finite(), "missing or nonfinite " + name)
    return value


def original(key, rows):
    window, feed, micro = key
    prior = START[window] - HOUR
    for row in rows:
        require((row["window"], row["signal"], row["execution"], row["micro"], row["mode"])
                == (window, feed, feed, micro, "daily"), "foreign daily sale")
        decision, entry, exit_time = (hour(row[k]) for k in ("decision", "entry", "exit"))
        require(not decision.hour % 6 and decision > prior and entry == decision + HOUR
                and entry + 24 * HOUR < END, "review overlaps prior sale or leaves daily calendar")
        require((row["reason"] == "stop" and entry <= exit_time < entry + 24 * HOUR)
                or (row["reason"] == "time" and exit_time == entry + 24 * HOUR),
                "invalid original exit")
        prior = exit_time
        yield row, entry, exit_time


def summarize(key, rows):
    require(rows, "missing daily cohort")
    results = {h: dict(count=len(rows), stops=0, gaps=0, hours=0, entry_hour_stops=0,
                       debit_hours=D(0), missing=0, unresolved=0, unsettled_debit="0",
                       stop_hours={}) for h in HORIZONS}
    for row, entry, original_exit in original(key, rows):
        marks = row["marks"]
        require(set(marks) == set(HORIZONS), "incomplete or unplanned marks")
        debit, buy = amount(row, "debit"), amount(row, "buy")
        require(debit > 0 and buy > 0, "invalid original debit or buy")
        original_values = tuple(amount(row, k) for k in AMOUNTS)
        threshold = buy * D(".85")
        for h in HORIZONS:
            mark = marks[h]
            scheduled = entry + h * HOUR
            stopped = row["reason"] == "stop" and original_exit < scheduled
            expected = original_exit if stopped else scheduled
            require(hour(mark["exit"]) == expected and mark["reason"] == ("stop" if stopped else "time"),
                    "incorrect stop priority or duration")
            values = tuple(amount(mark, k) for k in AMOUNTS)
            raw = amount(mark, "raw_exit")
            require(raw > 0 and min(values[:2]) > 0 and values[1] - debit == values[2],
                    "missing proceeds or changed debit")
            if stopped or h == 24:
                require(values == original_values, "changed daily sale or stop proceeds")
            if stopped:
                require(raw <= threshold, "stop price exceeds threshold")
            gap = stopped and raw < threshold
            require(mark["gap"] == ("1" if gap else "0"), "incorrect gap flag")
            elapsed = (expected - entry) // HOUR
            stats = results[h]
            stats["hours"] += elapsed
            stats["debit_hours"] += debit * elapsed
            if stopped:
                require(raw == amount(marks[24], "raw_exit"), "changed stop price")
                stats["stops"] += 1
                stats["gaps"] += int(gap)
                stats["entry_hour_stops"] += int(elapsed == 0)
                hist = stats["stop_hours"]
                hist[str(elapsed)] = 1 + hist.get(str(elapsed), 0)
    for stats in results.values():
        stats["debit_hours"] = str(stats["debit_hours"])
    return {str(h): results[h] for h in HORIZONS}


def analyze(cases):
    expected = set(product(START, ("kucoin", "binance"), ("0", "200")))
    require(set(cases) == expected, "incomplete or foreign comparison")
    output = {}
    try:
        for key, rows in cases.items():
            # Original daily matched Sales.csv counts, including the overlapping restart.
            count = 35 if key[0] == "restart" else 202 + int(key == ("full", "kucoin", "0"))
            require(len(rows) == count, "incomplete daily cohort")
            output["|".join(key)] = summarize(key, rows)
    except (KeyError, TypeError, ArithmeticError, AttributeError) as exc:
        raise ValueError("missing or malformed original sale or mark") from exc
    return output
