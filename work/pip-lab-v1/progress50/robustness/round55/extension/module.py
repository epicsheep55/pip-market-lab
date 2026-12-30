"""Inventory paid and refused purchase terms, separately from occupancy and lateness."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[3] / "ideas"
PIN = {1: ("round47", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"),
       2: ("round51", "9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119")}
START = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
CASES = tuple(product(START, ("kucoin", "binance"), ("0", "200")))
KNOWN = {"bought", "open", "close"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def archive():
    cases = {k: {lag: dict(reviews=[], sales=[]) for lag in PIN} for k in CASES}
    for lag, (folder, pin) in PIN.items():
        base = SOURCE / folder
        raw = (base / "Release.json").read_bytes()
        require(sha256(raw).hexdigest() == pin, "invalid release")
        hashes = json.loads(raw)["files"]
        for path, section in (("Reviews.csv", "reviews"), ("Sales.csv", "sales"),
                              ("Accounts.csv", "account")):
            raw = (base / path).read_bytes()
            require(sha256(raw).hexdigest() == hashes[path], "changed ledger")
            for row in csv.DictReader(raw.decode("utf-8-sig").splitlines()):
                leg = cases[row["window"], row["feed"], row["micro"]][lag]
                if section == "account":
                    require(section not in leg, "duplicate account")
                    leg[section] = row
                else:
                    leg[section].append(row)
    return cases


def check_leg(key, lag, data, choices, support):
    window, feed, micro = key
    summary, reviews = data["account"], data["reviews"]
    require(summary["missing"] == summary["unresolved"] == "0" and not summary["problem"]
            and D(summary["outstanding_debit"]) == 0, "unresolved ledger")
    require(len(reviews) == (END - START[window]) // (6 * HOUR), "incomplete calendar")
    cash = D(8)
    busy = START[window] - HOUR
    sales = iter(data["sales"])
    states = Counter()
    for n, review in enumerate(reviews):
        t = START[window] + 6 * n * HOUR
        when, coin, state = review["decision"], review["symbol"], review["status"]
        require(stamp(t) == when and choices.setdefault((feed, when), coin) == coin,
                "different review clock or nomination")
        states[state] += 1
        entry = t + lag * HOUR
        expiry = entry + 24 * HOUR
        if not coin or t <= busy or expiry >= END:
            expected = "blank" if not coin else "busy" if t <= busy else "late"
            require(state == expected, "incorrect skipped status")
            continue
        require(state in KNOWN and min(D(".62"), cash / 10) == D(".62"), "unsupported cap or result")
        terms = ()
        if state == "bought":
            sale = next(sales, None)
            require(sale is not None and sale["decision"] == when and sale["symbol"] == coin
                    and sale["entry"] == stamp(entry), "wrong funded appointment")
            busy = datetime.fromisoformat(sale["exit"]).replace(tzinfo=None)
            require(stamp(busy) == sale["exit"] and busy.minute == 0 and
                    ((sale["reason"] == "time" and busy == expiry)
                     or (sale["reason"] == "stop" and entry <= busy < expiry)), "bad settlement time")
            debit, credit = D(sale["debit"]), D(sale["credit"])
            require(0 < debit <= D(sale["cap"]) == D(".62") and credit > 0
                    and credit - debit == D(sale["net"]), "unreconciled lot")
            cash += credit - debit
            require(cash == D(sale["settled"]), "incorrect cash")
            terms = tuple(sale[f] for f in "entry exit reason units buy sell debit credit net gross cap".split())
        identity = (feed, micro, when, coin, lag)
        require(support.setdefault(identity, (state, terms)) == (state, terms),
                "conflicting terms across overlapping starts")
    require(next(sales, None) is None and cash == D(summary["cash"]) == D(summary["remaining_cash"]),
            "unmatched sale or terminal cash")
    for field, status in (("sales", "bought"), ("refused_close", "close"), ("refused_open", "open")):
        require(int(summary[field]) == states[status], "account count mismatch")


def inventory(key, pair, support):
    _, feed, micro = key
    fields = ("reviews nominations blanks both_busy both_late both_known one_only two_only neither_known "
              "one_paid two_paid one_close two_close one_open two_open jointly_paid "
              "one_unsupported two_unsupported cross_start_reuse close_reuse")
    counts = Counter({k: 0 for k in fields.split()})
    unsupported = []
    for one, two in zip(pair[1]["reviews"], pair[2]["reviews"], strict=True):
        when, coin = one["decision"], one["symbol"]
        require((when, coin) == (two["decision"], two["symbol"]), "unmatched nomination")
        a, b = one["status"], two["status"]
        counts["reviews"] += 1
        if not coin:
            require(a == b == "blank", "bad blank")
            counts["blanks"] += 1
            continue
        counts["nominations"] += 1
        counts["both_busy"] += a == b == "busy"
        counts["both_late"] += a == b == "late"
        counts["jointly_paid"] += a == b == "bought"
        resolved = []
        for lag, name, status in ((1, "one", a), (2, "two", b)):
            counts[name + "_paid"] += status == "bought"
            counts[name + "_close"] += status == "close"
            counts[name + "_open"] += status == "open"
            item = support.get((feed, micro, when, coin, lag))
            resolved.append(item[0] if item else None)
            counts["cross_start_reuse"] += int(bool(item) and status not in KNOWN)
        if "close" in resolved:
            require(all(r in ("close", None) for r in resolved), "inconsistent prior-close test")
            counts["close_reuse"] += resolved.count(None)
            resolved = ["close", "close"]
        if a == b == "late":
            continue
        if all(resolved):
            counts["both_known"] += 1
        elif any(resolved):
            counts["one_only" if resolved[0] else "two_only"] += 1
            unsupported.append(dict(decision=when, symbol=coin, missing_lag=resolved.index(None) + 1))
        else:
            counts["neither_known"] += 1
        counts["one_unsupported"] += resolved[0] is None and a != "late"
        counts["two_unsupported"] += resolved[1] is None and b != "late"
    require(counts["nominations"] == sum(counts[f] for f in
            ("both_known", "one_only", "two_only", "neither_known", "both_late")), "coverage mismatch")
    return dict(counts, single_timing_gaps=unsupported)


def analyze(cases):
    require(set(cases) == set(CASES), "unrecognized case set")
    pinned = archive()
    choices, support = {}, {}
    for key, pair in cases.items():
        require(set(pair) == {1, 2}, "missing timing")
        for lag, leg in pair.items():
            require(all(leg[f] == pinned[key][lag][f] for f in ("reviews", "sales", "account")),
                    "supplied ledger does not match archive")
            check_leg(key, lag, leg, choices, support)
    return {"|".join(k): inventory(k, pair, support) for k, pair in cases.items()}
