"""Reconcile archived restart eligibility and settled cash without repricing orders."""
import csv
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
CASES = tuple(product(("kucoin", "binance"), ("0", "200")))
START = datetime(2026, 8, 1)
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
CLOCK = tuple(START + n * 6 * HOUR for n in range((END - START) // (6 * HOUR)))
STATUSES = ("blank", "busy", "late", "close", "open", "bought")
TERMS = "entry exit reason units buy sell debit credit net gross".split()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def read(path):
    with (BASE / path).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def index(rows, offers=False):
    groups = {k: {} for k in CASES}
    for row in rows:
        if offers:
            if row["decision"] < stamp(START):
                continue
            feed = row["feed"]
        else:
            if row["window"] != "restart" or row["mode"] != "daily" or row["signal"] != row["execution"]:
                continue
            feed = row["signal"]
        key = feed, row["micro"]
        when = row.get("decision", "")
        require(key in groups and when not in groups[key], "duplicate or unknown record")
        groups[key][when] = row
    return groups


def check_offer(t, pick, item):
    require(item["symbol"] == pick and item["status"] in ("ok", "close", "open"),
            "missing or conflicting size evidence")
    if item["status"] != "ok":
        require(not any(item[f] for f in TERMS), "unexpected sale on refusal")
        return item["status"]
    require(all(item[f] for f in TERMS), "incomplete archived appointment")
    exit_time = datetime.fromisoformat(item["exit"]).replace(tzinfo=None)
    entry = t + HOUR
    require(item["entry"] == stamp(entry) and item["exit"] == stamp(exit_time)
            and exit_time.minute == 0 and entry + 24 * HOUR < END and
            ((item["reason"] == "time" and exit_time == entry + 24 * HOUR)
             or (item["reason"] == "stop" and entry <= exit_time < entry + 24 * HOUR)),
            "invalid daily horizon")
    units, buy, sell, debit, credit, net, gross = (D(item[k]) for k in TERMS[3:])
    require(min(units, buy, sell, credit) > 0 and D(".42") <= units * buy < debit <= D(".62")
            and credit - debit == net <= gross, "invalid archived amount")
    return "bought"


def ledger(account, reviews, offers, sales, clock=CLOCK):
    require(account["missing"] == account["unresolved"] == "0", "unavailable account")
    require(set(reviews) == {stamp(t) for t in clock}, "missing scheduled review")
    cash = minimum = available = D(8)
    minimum_cap = D(".62")
    pending = None
    evidence = {}
    reasons = Counter()
    used = set()
    for t in clock:
        when = stamp(t)
        if pending and when > pending["exit"]:
            cash = D(pending["settled"])
            minimum = min(minimum, cash)
            pending = None
        review = reviews[when]
        pick = review["symbol"]
        late = t + 25 * HOUR >= END
        cap = min(D(".62"), cash / 10)
        require(cap == D(".62"), "archived full-cap evidence not transferable")
        gate = ""
        if pick and not late:
            require(when in offers, "missing archived sizing evidence")
            used.add(when)
            gate = check_offer(t, pick, offers[when])
        expected = ("blank" if not pick else "busy" if pending else "late" if late else gate)
        require(review["status"] == expected, "review conflicts with archived eligibility")
        require((when in sales) == (expected == "bought"), "unmatched sale")
        reasons[expected] += 1
        evidence[when] = dict(pick=pick, status=expected, active=pending, late=late,
                              reduced_cap=cap < D(".62"), gate=gate)
        if expected in ("bought", "close", "open"):
            minimum_cap = min(minimum_cap, cap)
        if expected == "bought":
            sale = sales[when]
            require(all(sale[k] == offers[when][k] for k in ("symbol", *TERMS)), "wrong appointment")
            require(D(sale["cap"]) == cap and D(sale["debit"]) <= cap, "wrong original cap")
            require(cash - D(sale["debit"]) + D(sale["credit"]) == D(sale["settled"]),
                    "unreconciled settlement")
            available = min(available, cash - D(sale["debit"]))
            pending = sale
    if pending:
        cash = D(pending["settled"])
        minimum = min(minimum, cash)
    require(set(offers) == used and len(sales) == reasons["bought"], "unmatched archived row")
    require(cash == D(account["cash"]) and reasons["bought"] == int(account["sales"])
            and reasons["close"] == int(account["refused_close"])
            and reasons["open"] == int(account["refused_open"]), "inconsistent account summary")
    last = max(t for t in clock if t + 25 * HOUR < END)
    report = dict(min_cash=str(minimum), min_cap=str(minimum_cap),
                  min_after_debit=str(available), final_cash=str(cash),
                  missing=0, unresolved=0, last_possible=stamp(last),
                  reason_counts={k: reasons[k] for k in STATUSES}, unshared_flags={})
    return report, evidence


def flags(sale, other):
    active = other["active"]
    return dict(nomination=other["pick"] != sale["symbol"], occupied=bool(active),
                close=other["status"] == "close", open=other["status"] == "open",
                cash=other["reduced_cap"], horizon=other["late"], data=False,
                other_pick=other["pick"], other_status=other["status"],
                active_decision=active["decision"] if active else "",
                active_symbol=active["symbol"] if active else "",
                active_exit=active["exit"] if active else "")


def analyze(rows):
    accounts = index(read("source/Accounts.csv"))
    reviews = index(read("source/Reviews.csv"))
    offers = index(read("robustness/round29/Opportunities.csv"), offers=True)
    sales = index(rows)
    require(len(rows) == 140 and all(len(group) == 35 for group in sales.values()), "wrong restart cohort")
    results, evidence = {}, {}
    for case in CASES:
        require(set(accounts[case]) == {""}, "missing case")
        results[case], evidence[case] = ledger(accounts[case][""], reviews[case], offers[case], sales[case])
    for case in CASES:
        opposite = ("binance" if case[0] == "kucoin" else "kucoin", case[1])
        unshared = results[case]["unshared_flags"]
        for when, sale in sales[case].items():
            ref = sales[opposite].get(when)
            shared = bool(ref and ref["symbol"] == sale["symbol"] and ref["entry"] == sale["entry"])
            observed = flags(sale, evidence[opposite][when])
            require(sale["pair"] == ("shared" if shared else "unshared"), "wrong pair classification")
            require(all(sale[k] == observed[k] for k in ("other_pick", "other_status",
                        "active_decision", "active_symbol", "active_exit")), "opposing evidence differs")
            if not shared:
                unshared[when] = observed
        require(len(unshared) == 8, "unexpected unshared count")
    return {"|".join(key): value for key, value in results.items()}
