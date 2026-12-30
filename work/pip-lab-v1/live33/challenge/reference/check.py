"""PIP-470 phase 1. Reconcile PIP-440's two original diagonals, no repricing.

Stored close/open refusals are checked against the original status counts.
The observed stop time is tested for eligibility, not for first price contact.
"""

from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
ORIGINAL = LAB / "progress50/ideas/round47/breadth"
SWITCH = LAB / "relay128/ideas"
FEEDS = ("kucoin", "binance")
WINDOWS = {"full": datetime(2025, 8, 1, tzinfo=UTC),
           "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
KEYS = tuple(product(WINDOWS, FEEDS, ("0", "200")))
KEY = ("window", "feed", "micro")
LOCKS = {
    "Choices": (ORIGINAL / "Choices.csv", "a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7"),
    "Ranks": (ORIGINAL / "Ranks.csv", "4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355"),
    "Schedule": (SWITCH / "breadth/Schedule.csv", "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"),
    "Reviews": (SWITCH / "Reviews.csv", "5dd30e39bbde5016ac1f39d1f66bd89f7f40b93840be47cfeda3f4bb1ab17726"),
    "Sales": (SWITCH / "Sales.csv", "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f"),
    "Accounts": (SWITCH / "Accounts.csv", "06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdfa98aa2175595a"),
    "Summary": (SWITCH / "Summary.csv", "87bb97af0d0bed487aa0f678bdcc5267095ac4d21575fbe172e963cdd5f8ea92"),
    "Branches": (SWITCH / "Branches.csv", "21d2bce6695257c91591a1cddd1c8f2b8e068c971eba92b885d517cbf45ed21a"),
}


def require(ok, detail):
    if not ok:
        raise ValueError(f"PIP-440 diagonal mismatch: {detail}")


def indexed(name, columns):
    path, digest = LOCKS[name]
    with path.open("rb") as src:
        data = src.read(524288)
    require(len(data) < 524288 and sha256(data).hexdigest() == digest, name)
    result = {}
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        key = tuple(row[c] for c in columns)
        require(key not in result, (name, "duplicate", key))
        result[key] = row
    return result


def calendar(window):
    t = WINDOWS[window]
    while t < END:
        yield t, t.strftime("%Y-%m-%dT%H:%MZ")
        t += 6 * HOUR


def nominations():
    choices = indexed("Choices", ("decision",))
    ranks = indexed("Ranks", ("feed", "decision"))
    schedule = indexed("Schedule", ("feed", "decision"))
    require(len(schedule) == len(ranks) == 2 * len(choices) == 3896, "schedule lengths")
    for _, stamp in calendar("full"):
        for feed in FEEDS:
            k = feed, stamp
            row, source = schedule[k], ranks[k]
            symbol = choices[stamp,][feed]
            require(symbol == source["winner"] == row["symbol"], (k, "nomination"))
            require(row["rising"] == source["rising"] and 0 <= int(row["rising"]) <= 7, k)
            hours = "" if not symbol else "72" if source["rising"] == "7" else "24"
            require(row["hours"] == hours, (k, "scheduled hours"))
    return schedule


def check_review(expected, row, last_exit):
    """Eligibility on the review clock, with the originally committed horizon."""
    k = expected["feed"], expected["decision"]
    decision = datetime.fromisoformat(expected["decision"])
    symbol, status = row["symbol"], row["status"]
    require(symbol == expected["symbol"], (k, "review symbol"))
    require(expected["hours"] == ("" if not symbol else
            "72" if expected["rising"] == "7" else "24"), (k, "scheduled hours"))
    entry = decision + HOUR
    expiry = entry + int(expected["hours"] or "0") * HOUR
    if not symbol:
        require(status == "blank", k)
    elif decision <= last_exit:
        require(status == "busy", (k, "occupied through sale hour"))
    elif expiry >= END:
        require(status == "late", (k, "insufficient horizon"))
    else:
        require(status in ("close", "open", "bought"), (k, "review status"))
    return entry, expiry


def check_sale(sale, symbol, entry, expiry):
    k = sale["feed"], sale["decision"]
    require(symbol == sale["symbol"] and datetime.fromisoformat(sale["entry"]) == entry, k)
    last_exit = datetime.fromisoformat(sale["exit"])
    require((sale["reason"] == "stop" and entry <= last_exit < expiry) or
            (sale["reason"] == "time" and last_exit == expiry), (k, "exit timing"))
    return last_exit


def verify():
    schedule = nominations()
    reviews = indexed("Reviews", KEY + ("decision",))
    sales = indexed("Sales", KEY + ("decision",))
    accounts, summaries = indexed("Accounts", KEY), indexed("Summary", KEY)
    branches = indexed("Branches", KEY + ("hours",))
    require(accounts.keys() == summaries.keys() == set(KEYS), "original accounts")
    require(len(branches) == 16 and len(reviews) == 9744 and len(sales) == 564, "source counts")
    results = []
    for key in KEYS:
        window, feed, micro = key
        acct, summary = accounts[key], summaries[key]
        cash, gross, debit = D(8), D(0), D(0)
        counts, named, funded = Counter(), Counter(), Counter()
        last_exit = WINDOWS[window] - HOUR
        for _, stamp in calendar(window):
            k = key + (stamp,)
            expected, row = schedule[feed, stamp], reviews.pop(k)
            symbol, status = row["symbol"], row["status"]
            h = expected["hours"]
            entry, expiry = check_review(expected, row, last_exit)
            counts[status] += 1
            named[h] += 1
            require((status == "bought") == (k in sales), (k, "unpaired sale"))
            if status != "bought":
                continue
            sale = sales.pop(k)
            last_exit = check_sale(sale, symbol, entry, expiry)
            reason = sale["reason"]
            counts["stops"] += int(reason == "stop")
            funded[h] += 1
            paid, received = D(sale["debit"]), D(sale["credit"])
            require(D("0.42") <= paid <= D(sale["cap"]) == min(D("0.62"), cash / 10), k)
            require(received - paid == D(sale["net"]), (k, "net"))
            cash += received - paid
            gross += D(sale["gross"])
            debit += paid
            require(cash == D(sale["settled"]), (k, "settled cash"))
        for h in ("24", "72"):
            branch = branches[key + (h,)]
            require((named[h], funded[h]) == (int(branch["named"]), int(branch["funded"])), (key, h))
        for name, status in (("busy", "busy"), ("late", "late"), ("close", "close"),
                             ("opening", "open"), ("sales", "bought"), ("stops", "stops")):
            require(counts[status] == int(summary[name]), (key, name))
        require(counts["blank"] + int(summary["nominations"]) == int(summary["reviews"])
                == (END - WINDOWS[window]).days * 4, (key, "calendar"))
        require(acct["refused_close"] == summary["close"] and acct["refused_open"] == summary["opening"], key)
        for field in ("sales", "stops", "cash", "gross", "cost", "missing", "unresolved"):
            require(D(acct[field]) == D(summary[field]), (key, field))
        require(acct["missing"] == acct["unresolved"] == acct["outstanding_debit"] == "0"
                and acct["problem"] == "", (key, "unresolved account"))
        require(cash == D(acct["remaining_cash"]) == D(summary["cash"]), (key, "end cash"))
        require(debit == D(summary["delayed_debit"]) and gross == D(summary["gross"])
                and gross - D(summary["cost"]) == D(summary["net"]) == cash - 8, (key, "totals"))
        result = {f: summary[f] for f in (*KEY, "reviews", "nominations", "busy", "late",
                  "close", "opening", "sales", "cash", "gross", "cost", "net", "stops",
                  "missing", "unresolved")}
        result.update(blank=str(counts["blank"]), h24=str(funded["24"]), h72=str(funded["72"]),
                      outstanding_debit=acct["outstanding_debit"], debit=summary["delayed_debit"])
        results.append(result)
    require(not reviews and not sales, "rows outside calendar")
    return results


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
