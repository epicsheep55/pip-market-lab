"""Reconcile funded reviews to actual exits on all 52 archived full histories."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43", "r47", "r49", "r51", "r55")
CASES = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
BOUNDS = tuple(datetime(y, m, 1) for y, m in ((2025, 8), (2025, 12), (2026, 4), (2026, 8), (2026, 12)))
HOUR = timedelta(hours=1)
END = BOUNDS[-1]
SPECIAL = {"r35": "Assessments.csv", "r43": "Renewals.csv"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def archive(rule):
    directory = BASE / ("source" if rule == "daily" else "ideas/round" + rule[1:])
    receipt = directory / ("Receipt.json" if rule == "daily" else "Release.json")
    hashes = json.loads(receipt.read_bytes())["files"]
    paths = ["Reviews.csv", "Sales.csv", "Accounts.csv"]
    if rule in SPECIAL:
        paths.append(SPECIAL[rule])
    groups = {k: {name: [] for name in paths} for k in CASES if k[0] == rule}
    for filename in paths:
        data = (directory / filename).read_bytes()
        require(sha256(data).hexdigest() == hashes[filename], "changed economic records")
        for row in csv.DictReader(data.decode("utf-8-sig").splitlines()):
            if row["window"] != "full":
                continue
            if rule == "daily" and (row["mode"] != "daily" or row["execution"] != row["signal"]):
                continue
            groups[rule, row.get("feed", row.get("signal")), row["micro"]][filename].append(row)
    return groups


def check_exit(rule, sale, t, extra, choices):
    entry = t + (2 if rule == "r51" else 1) * HOUR
    require(sale["entry"] == stamp(entry), "incorrect entry delay")
    actual = datetime.fromisoformat(sale["exit"]).replace(tzinfo=None)
    require(stamp(actual) == sale["exit"] and actual.minute == 0 and entry <= actual < END,
            "invalid or unresolved settlement")
    horizon, reason = 24, "time"
    if rule in SPECIAL:
        require(extra["decision"] == stamp(t) and extra["symbol"] == sale["symbol"],
                "missing separate exit assessment")
        flag = extra["status"]
        if rule == "r35":
            request = D(extra["estimate"]) < D(sale["debit"])
            require(flag == ("request" if request else "keep"), "unsupported early-sale request")
            if request:
                horizon, reason = 7, "early"
        else:
            assessment = t + 24 * HOUR
            fresh = choices[stamp(t + 18 * HOUR)]
            require(extra["review"] == stamp(assessment) and extra["fresh"] == fresh,
                    "renewal does not match prior nomination")
            if actual < assessment:
                require(flag == "stopped", "renewal after prior stop")
            elif fresh != sale["symbol"]:
                require(flag == "different", "renewal without matching coin")
            else:
                require(flag in ("extended", "close", "open"), "unsupported renewal state")
                if flag == "extended":
                    horizon = 48
    expiry = entry + horizon * HOUR
    require(expiry < END and ((sale["reason"] == reason and actual == expiry)
            or (sale["reason"] == "stop" and actual < expiry)), "incorrect sale state or hour")
    return actual


def verify(rule, reviews, sales, extras):
    require(len(reviews) == 1948, "missing or extra review")
    require(len(extras) == (len(sales) if rule in SPECIAL else 0), "unmatched assessment")
    choices = {row["decision"]: row["symbol"] for row in reviews}
    latest = BOUNDS[0] - HOUR
    previous = {}
    output = {}
    cursor = sale_index = 0
    for block, start, end in zip("ABCD", BOUNDS[:-1], BOUNDS[1:], strict=True):
        counts = Counter()
        held_in = int(latest >= start)
        for i in range(4 * (end - start).days):
            t = start + i * 6 * HOUR
            review = reviews[cursor]
            cursor += 1
            when, coin, state = review["decision"], review["symbol"], review["status"]
            require(stamp(t) == when, "incorrect review clock")
            counts[state] += 1
            if not coin:
                require(state == "blank", "blank mismatch")
            elif t <= latest:
                require(state == "busy", "occupied through sale hour")
            elif t + (26 if rule == "r51" else 25) * HOUR >= END:
                require(state == "late", "missing horizon restriction")
            elif rule == "r25" and coin in previous and t - previous[coin] < 168 * HOUR:
                require(state == "budget", "unexpired weekly purchase limit")
            elif state == "bought":
                require(sale_index < len(sales), "purchase without settled sale")
                sale = sales[sale_index]
                require(sale["decision"] == when and sale["symbol"] == coin, "unmatched purchase")
                extra = extras[sale_index] if extras else None
                latest = check_exit(rule, sale, t, extra, choices)
                previous[coin] = t
                sale_index += 1
            else:
                require(state in ("close", "open"), "unexplained missing purchase")
        exits = sum(stamp(start) <= row["exit"] < stamp(end) for row in sales)
        held_out = int(latest >= end)
        require(held_in + counts["bought"] == exits + held_out, "unreconciled settlement block")
        output[block] = dict(reviews=counts.total(), nominations=counts.total()-counts["blank"],
                             buy_decisions=counts["bought"], missing=0, blanks=counts["blank"],
                             sold=exits, held_in=held_in, held_out=held_out, statuses=dict(counts))
    require(sale_index == len(sales), "sale without review")
    return output


def analyze(cases):
    require(set(cases) == set(CASES), "expected all 52 full ledgers")
    for path, pin in (("evidence/round51/Receipt.json", "1e1ab86457fabdf50bdd54c87542abe53ab1f839061eb86922e9714631c79435"),
                      ("ops/Periods.json", "55e53a98c1e67c6b6149d05d490b5f3b177cadbb2898bd4139c2c39e80a4c8ca")):
        require(sha256((BASE / path).read_bytes()).hexdigest() == pin, "changed comparison reference")
    results = {}
    for rule in RULES:
        for key, data in archive(rule).items():
            sales = cases[key]
            require(sales == data["Sales.csv"], "supplied sales disagree with release")
            account, = data["Accounts.csv"]
            require(account["missing"] == account["unresolved"] == "0" and
                    D(account.get("outstanding_debit", "0")) == 0 and not account.get("problem")
                    and int(account["sales"]) == len(sales), "unresolved full history")
            results["|".join(key)] = verify(rule, data["Reviews.csv"], sales, data.get(SPECIAL.get(rule), []))
    return results
