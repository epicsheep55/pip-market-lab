"""Verify six-hour calendar completeness before interpreting an empty settlement month."""
import csv
from calendar import monthrange
from collections import Counter
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41")
START = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
CASES = tuple(product(RULES, START, ("kucoin", "binance"), ("0", "200")))
COINS = {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def calendar(start):
    return [(start + i * 6 * HOUR, stamp(start + i * 6 * HOUR))
            for i in range((END - start) // (6 * HOUR))]


CALENDARS = {w: calendar(start) for w, start in START.items()}


def key(rule, row):
    if rule == "daily":
        require(row["execution"] == row["signal"] and row["mode"] == "daily", "wrong daily feed")
        feed = row["signal"]
    else:
        feed = row["feed"]
    return rule, row["window"], feed, row["micro"]


def recorded(rule):
    path = BASE / ("source" if rule == "daily" else "ideas/round" + rule[1:]) / "Reviews.csv"
    groups = {case: [] for case in CASES if case[0] == rule}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if rule == "daily" and (row["mode"] != "daily" or row["signal"] != row["execution"]):
                continue
            case = key(rule, row)
            require(case in groups, "unknown review case")
            groups[case].append(row)
    return groups


def sale_end(case, sale, t, symbol):
    rule = case[0]
    entry = t + HOUR
    require(key(rule, sale) == case and sale["symbol"] == symbol and sale["decision"] == stamp(t)
            and sale["entry"] == stamp(entry), "purchase disagrees with review")
    exit_time = datetime.fromisoformat(sale["exit"]).replace(tzinfo=None)
    require(exit_time.minute == 0 and sale["exit"] == stamp(exit_time) and exit_time < END,
            "invalid UTC sale hour")
    reason = sale["reason"]
    require((reason == "time" and exit_time == entry + 24 * HOUR)
            or (reason == "stop" and entry <= exit_time < entry + 24 * HOUR)
            or (reason == "early" and rule == "r35" and exit_time == entry + 7 * HOUR),
            "sale outside allowed horizon")
    return exit_time


def verify(case, reviews, purchases):
    rule, window, _, _ = case
    expected = CALENDARS[window]
    months = Counter(r["decision"][:7] for r in reviews)
    required = dict.fromkeys(when[:7] for _, when in expected)
    partial = [ym for ym in required if months[ym] != 4 * monthrange(int(ym[:4]), int(ym[5:]))[1]]
    require(not partial and set(months) == set(required), f"{case}: incomplete calendar {partial}")
    busy = START[window] - HOUR
    last_buy = {}
    states = Counter()
    sales = iter(purchases)
    for (t, when), review in zip(expected, reviews, strict=True):
        require(review["decision"] == when, f"{case}: missing or reordered review at {when}")
        symbol, status = review["symbol"], review["status"]
        states[status] += 1
        require(symbol == "" or symbol in COINS, "invalid nominee")
        if not symbol:
            require(status == "blank", "wrong blank status")
        elif t <= busy:
            require(status == "busy", "sale-hour occupancy mismatch")
        elif t + 25 * HOUR >= END:
            require(status == "late", "missing horizon restriction")
        elif rule == "r25" and symbol in last_buy and t - last_buy[symbol] < 168 * HOUR:
            require(status == "budget", "weekly budget restriction missing")
        elif status == "bought":
            sale = next(sales, None)
            require(sale is not None, "recorded purchase without sale")
            busy = sale_end(case, sale, t, symbol)
            last_buy[symbol] = t
        else:
            require(status in ("open", "close"), "unexplained skipped review")
    require(next(sales, None) is None and states["bought"] == len(purchases), "extra sale")
    return dict(reviews=len(reviews), purchases=states["bought"], partial=partial, missing=0,
                months=dict(months), statuses=dict(states))


def analyze(cases):
    require(set(cases) == set(CASES), "expected all 64 sealed cases")
    result = {}
    for rule in RULES:
        for case, reviews in recorded(rule).items():
            result["|".join(case)] = verify(case, reviews, cases[case])
    return result
