"""Check full review clocks once, then count review and purchase days by UTC window."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import product
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[3] / "ideas/round47"
RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
AGREEMENT = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
CASES = tuple(product(("kucoin", "binance"), ("0", "200")))
START, END = datetime(2025, 8, 1), datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
STATES = ("blank", "busy", "close", "open", "late", "bought")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def read_full(filename, digest):
    raw = (SOURCE / filename).read_bytes()
    require(sha256(raw).hexdigest() == digest, "source differs from receipt")
    groups = {case: [] for case in CASES}
    for row in csv.DictReader(raw.decode("utf-8-sig").splitlines()):
        if row["window"] == "full":
            groups[row["feed"], row["micro"]].append(row)
    return groups


def archived():
    raw = (SOURCE / "Release.json").read_bytes()
    require(sha256(raw).hexdigest() == RELEASE, "unknown PIP-388 release")
    files = json.loads(raw)["files"]
    require(files["Agreement.json"] == AGREEMENT ==
            sha256((SOURCE / "Agreement.json").read_bytes()).hexdigest(), "unknown PIP-388 agreement")
    return read_full("Reviews.csv", files["Reviews.csv"]), read_full("Sales.csv", files["Sales.csv"])


def audit(reviews, sales, start=START, end=END):
    ndays = (end - start).days
    require(len(reviews) == ndays * 4, "incomplete six-hour calendar")
    purchases = iter(sales)
    occupied = start - HOUR
    days = [Counter() for _ in range(ndays)]
    for i, row in enumerate(reviews):
        t = start + i * 6 * HOUR
        require(row["decision"] == stamp(t), "review skipped, duplicated or out of order")
        status, coin = row["status"], row["symbol"]
        days[i // 4][status] += 1
        if not coin:
            require(status == "blank", "incorrect blank review")
        elif t <= occupied:
            require(status == "busy", "incorrect occupied review")
        elif t + 25 * HOUR >= end:
            require(status == "late", "insufficient holding horizon")
        elif status == "bought":
            sale = next(purchases, None)
            require(sale and sale["decision"] == row["decision"] and sale["symbol"] == coin
                    and sale["entry"] == stamp(t + HOUR), "purchase does not match sale")
            occupied = datetime.fromisoformat(sale["exit"]).replace(tzinfo=None)
            require(stamp(occupied) == sale["exit"] and occupied.minute == 0 and
                    ((sale["reason"] == "time" and occupied == t + 25 * HOUR) or
                     (sale["reason"] == "stop" and t + HOUR <= occupied < t + 25 * HOUR)),
                    "invalid settlement time")
        else:
            require(status in ("close", "open"), "unexplained skipped review")
    require(next(purchases, None) is None, "extra or unmatched sale")
    return days


def summarize(days):
    require(all(d.total() == 4 for d in days), "partial day")
    statuses = sum(days, Counter())
    unreviewed = sum(not d.total() for d in days)
    blank = sum(d["blank"] == 4 for d in days)
    unfunded = sum(d["bought"] == 0 for d in days)
    return dict(days=len(days), unreviewed_days=unreviewed, blank_days=blank,
                unfunded_days=unfunded, nominated_unfunded_days=unfunded - blank,
                reviews=statuses.total(), **{s + "_reviews": statuses[s] for s in STATES})


def windows(days):
    starts = [datetime(2025 + i // 12, 1 + i % 12, 1) for i in range(7, 24)]
    require(len(days) == (END - START).days and starts[0] == START and starts[-1] == END,
            "incomplete monthly sequence")
    return {a.strftime("%Y-%m"): summarize(days[(a - START).days:(b - START).days])
            for a, b in zip(starts, starts[4:])}


def analyze(cases):
    require(set(cases) == set(CASES), "expected four original full cases")
    reviews, recorded = archived()
    result = {}
    for key, sales in cases.items():
        require(sales == recorded[key], "supplied purchases differ from full archive")
        result["|".join(key)] = windows(audit(reviews[key], sales))
    return result
