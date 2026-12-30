"""Verify decision clocks and distinguish commitments from already funded positions."""
import csv
from collections import Counter
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
CASES = tuple(product(RULES, ("full", "restart"), ("kucoin", "binance"), ("0", "200")))
BOUNDARIES = tuple(datetime(y, m, 1) for y, m in
                   ((2025, 8), (2025, 12), (2026, 4), (2026, 8), (2026, 12)))
BLOCKS = dict(zip("ABCD", zip(BOUNDARIES, BOUNDARIES[1:])))
BLOCKS["R"] = BLOCKS["D"]
END = BOUNDARIES[-1]
HOUR = timedelta(hours=1)
STATES = ("blank", "busy", "late", "budget", "close", "open", "bought")
COINS = {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def identity(rule, row):
    if rule == "daily":
        require(row["mode"] == "daily" and row["signal"] == row["execution"], "wrong daily feed")
        feed = row["signal"]
    else:
        feed = row["feed"]
    return rule, row["window"], feed, row["micro"]


def archive(rule):
    path = BASE / ("source" if rule == "daily" else "ideas/round" + rule[1:]) / "Reviews.csv"
    groups = {k: [] for k in CASES if k[0] == rule}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if rule == "daily" and (row["mode"] != "daily" or row["signal"] != row["execution"]):
                continue
            key = identity(rule, row)
            require(key in groups, "unknown review case")
            groups[key].append(row)
    return groups


def check_sale(key, row, symbol, t):
    rule = key[0]
    entry = t + HOUR
    require(identity(rule, row) == key and row["symbol"] == symbol and row["decision"] == stamp(t)
            and row["entry"] == stamp(entry), "purchase disagrees with review")
    sale = datetime.fromisoformat(row["exit"]).replace(tzinfo=None)
    require(sale.minute == 0 and stamp(sale) == row["exit"] and sale < END, "invalid settlement time")
    horizons = (24, 48) if rule == "r43" and entry + 48 * HOUR < END else (24,)
    require((row["reason"] == "stop" and entry <= sale < entry + max(horizons) * HOUR)
            or (row["reason"] == "time" and any(sale == entry + h * HOUR for h in horizons))
            or (row["reason"] == "early" and rule == "r35" and sale == entry + 7 * HOUR),
            "settlement outside allowed horizon")
    return t, entry, sale


def boundary(last, t):
    if last is None:
        return 0, 0
    decision, entry, sale = last
    return int(decision < t <= entry), int(entry < t <= sale)


def verify(key, reviews, sales):
    rule, window, _, _ = key
    blocks = "ABCD" if window == "full" else "R"
    slots = iter(reviews)
    purchases = iter(sales)
    prior = None
    bought = {}
    report = {}
    for block in blocks:
        start, end = BLOCKS[block]
        days = (end - start).days
        unpaid_in, held_in = boundary(prior, start)
        counts = Counter()
        for i in range(4 * days):
            t = start + 6 * i * HOUR
            row = next(slots, None)
            require(row is not None and row["decision"] == stamp(t), f"review gap at {t}")
            symbol, status = row["symbol"], row["status"]
            require(symbol == "" or symbol in COINS, "unknown nominee")
            counts[status] += 1
            if not symbol:
                require(status == "blank", "incorrect blank status")
            elif prior is not None and t <= prior[2]:
                require(status == "busy", "premature reentry or wrong occupied status")
            elif t + 25 * HOUR >= END:
                require(status == "late", "incomplete holding horizon")
            elif rule == "r25" and symbol in bought and t - bought[symbol] < 168 * HOUR:
                require(status == "budget", "weekly budget overlap")
            elif status == "bought":
                trade = next(purchases, None)
                require(trade is not None, "purchase lacks settlement")
                prior = check_sale(key, trade, symbol, t)
                bought[symbol] = t
            else:
                require(status in ("open", "close"), "unresolved review")
        unpaid_out, held_out = boundary(prior, end)
        report[block] = dict(days=days, reviews=counts.total(), bought=counts["bought"],
                             missing=0, partial=False, unpaid_in=unpaid_in, unpaid_out=unpaid_out,
                             held_in=held_in, held_out=held_out, reentry_violations=0,
                             statuses={k: counts[k] for k in STATES})
    require(next(slots, None) is None and next(purchases, None) is None, "extra review or sale")
    require(not any(boundary(prior, END)), "unresolved terminal position")
    return report


def analyze(cases):
    require(set(cases) == set(CASES), "expected all 72 sealed accounts")
    out = {}
    for rule in RULES:
        for key, reviews in archive(rule).items():
            _, _, feed, micro = key
            out.setdefault("|".join((rule, feed, micro)), {}).update(verify(key, reviews, cases[key]))
    return out
