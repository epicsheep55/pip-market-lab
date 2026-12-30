"""Reconcile every matched daily review with its counterfactual opportunity."""
from collections import Counter
from datetime import datetime, timedelta
from itertools import product


START = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
FEEDS = ("kucoin", "binance")
CHARGES = ("0", "200")
SYMBOLS = {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def utc(time):
    return time.isoformat(timespec="minutes") + "Z"


def schedule(start):
    return [(t, utc(t)) for t in
            (start + n * 6 * HOUR for n in range((END - start) // (6 * HOUR)))]


def validate_sale(row, time):
    require(row.get("entry") == utc(time + HOUR), "missing or wrong purchase time")
    exit_time = datetime.fromisoformat(row.get("exit") or "").replace(tzinfo=None)
    require(row["exit"] == utc(exit_time) and not exit_time.minute
            and time + HOUR <= exit_time <= time + 25 * HOUR < END,
            "missing or invalid daily settlement time")
    return exit_time


def reconcile(calendar, reviews, opportunities, full):
    require(len(reviews) == len(calendar), "review count differs from schedule")
    counts = Counter()
    occupied_until = None
    for time, when in calendar:
        require(when in reviews, "missing scheduled review")
        row = reviews[when]
        symbol, status = row["symbol"], row["status"]
        require(symbol == "" or symbol in SYMBOLS, "invalid symbol")
        busy = occupied_until is not None and time <= occupied_until
        if not symbol:
            require(status == "blank" and when not in opportunities, "invalid blank review")
            counts["blank"] += 1
            continue
        if time + 25 * HOUR >= END:
            require(status == ("busy" if busy else "late") and when not in opportunities,
                    "review lacks room for the scheduled exit")
            counts["too_late"] += 1
            continue
        require(when in opportunities, "unexamined nomination")
        item = opportunities[when]
        require(item["symbol"] == symbol, "opportunity symbol differs from nomination")
        result = item["status"]
        require(result in ("close", "open", "ok"), "unknown opportunity status")
        exit_time = validate_sale(item, time) if result == "ok" else None
        counts["opportunities"] += 1
        counts["eligible"] += int(result == "ok")
        if busy:
            require(status == "busy", "attempt before previous sale cleared")
            counts["blocked"] += 1
            counts["blocked_" + ("eligible" if result == "ok" else result)] += 1
        else:
            require(status == ("bought" if result == "ok" else result),
                    "purchase or size refusal differs from record")
            if result == "ok":
                occupied_until = exit_time
                counts["bought"] += 1
            else:
                counts["refused_" + result] += 1
    if full:
        require(len(opportunities) == counts["opportunities"], "extra or off-calendar opportunity")
    require(counts["eligible"] == counts["bought"] + counts["blocked_eligible"],
            "unreconciled eligible total")
    fields = ("blank", "too_late", "opportunities", "eligible", "bought", "refused_close",
              "refused_open", "blocked", "blocked_eligible", "blocked_close", "blocked_open")
    return dict(reviews=len(calendar), missing=0, **{f: counts[f] for f in fields})


def analyze(opportunities, reviews):
    samples = {key: {} for key in product(FEEDS, CHARGES)}
    for row in opportunities:
        key, when = (row["feed"], row["micro"]), row["decision"]
        require(key in samples and when not in samples[key], "unknown or duplicate opportunity")
        samples[key][when] = row
    observed = {key: {} for key in product(START, FEEDS, CHARGES)}
    choices = {}
    for row in reviews:
        if row["mode"] != "daily" or row["signal"] != row["execution"]:
            continue
        key, when = (row["window"], row["signal"], row["micro"]), row["decision"]
        require(key in observed and when not in observed[key], "unknown or duplicate review")
        require(choices.setdefault((row["signal"], when), row["symbol"]) == row["symbol"],
                "different nominations at the same feed and review")
        observed[key][when] = row
    calendars = {window: schedule(start) for window, start in START.items()}
    return {"|".join(key): reconcile(calendars[key[0]], rows, samples[key[1:]], key[0] == "full")
            for key, rows in observed.items()}
