"""Independent count audit of the archived PIP-426 tables, without repricing."""
import csv
import hashlib
import io
import json
import sqlite3
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product


PIN = "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
PATH = "decision symbol entry exit reason"
KEYS = dict(decision="decision", choice="decision symbol", interval="entry exit",
            path=PATH, purchased="decision symbol units", closed=PATH+" units",
            priced=PATH+" units buy sell", flow=PATH+" units buy sell debit credit net",
            exit="exit")
FIELDS = KEYS["flow"].split()
NUMERIC = set("units buy sell debit credit net".split())


def require(ok, why):
    if not ok:
        raise ValueError(why)


def pin(sales, reviews, accounts, agreement):
    require(type(agreement) is dict and hashlib.sha256(
        (json.dumps(agreement, sort_keys=True, indent=2) + "\n").encode()).hexdigest() == PIN,
        "The original agreement must bind the three tables")
    for name, rows in (("Sales", sales), ("Reviews", reviews), ("Accounts", accounts)):
        require(type(rows) is list and len(rows) == agreement["verified"][name]
                and type(rows[0]) is dict, "Invalid ledger length")
        columns = tuple(rows[0])
        require(all(type(r) is dict and tuple(r) == columns
                    and all(type(v) is str for v in r.values()) for r in rows),
                "Expected complete string-valued rows")
        out = io.StringIO(newline="")
        writer = csv.DictWriter(out, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        require(hashlib.sha256(out.getvalue().encode()).hexdigest() ==
                agreement["files"][name + ".csv"], "Altered " + name)


def case(r):
    return r["window"], r["feed"], r["micro"]


def key(row, name, with_feed=False):
    return ((row["feed"],) if with_feed else ()) + tuple(
        Fraction(row[k]) if k in NUMERIC else row[k] for k in KEYS[name].split())


def counts(db, rows, reviews, window, with_feed):
    prefix = "feed, " if with_feed else ""
    result = {"review_slots": len({(r["feed"] if with_feed else "", r["decision"])
                                   for r in reviews})}
    for name, fields in KEYS.items():
        columns = prefix + ", ".join(fields.split())
        # SQL uses canonical rational strings and separate columns, never a
        # concatenated identifier or an approximate floating point value.
        sql = ("SELECT count(*) FROM (SELECT DISTINCT " + columns
               + " FROM records WHERE (?='all' OR start= ?))")
        n = db.execute(sql, (window, window)).fetchone()[0]
        unique = {key(r, name, with_feed) for r in rows}
        require(n == len(unique), "SQL and tuple keys disagree for " + name)
        result[name] = n
    return result


def reconcile(sales, reviews, accounts, agreement):
    purchased = [(case(r), r["decision"], r["symbol"]) for r in reviews if r["status"] == "bought"]
    require(purchased == [(case(r), r["decision"], r["symbol"]) for r in sales],
            "Funded reviews and sales must correspond in order")
    require(len(set(purchased)) == len(purchased), "Repeated case identity")
    require(tuple(map(case, accounts)) == CASES, "Wrong account lineage")
    by_case = {}
    for account in accounts:
        ident = case(account)
        rows = [r for r in sales if case(r) == ident]
        calendar = [r for r in reviews if case(r) == ident]
        statuses = agreement["comparisons"]["|".join(ident)]["counts"]
        require(Counter(r["status"] for r in calendar) == Counter(statuses),
                "Review outcomes changed")
        require(len(rows) == int(account["sales"]) == statuses["bought"], "Sales count mismatch")
        cash = Fraction(8)
        for row in rows:
            require(Fraction(row["units"]) > 0 and Fraction(row["credit"]) -
                    Fraction(row["debit"]) == Fraction(row["net"]), "Inconsistent lot or flow")
            cash += Fraction(row["net"])
            require(cash == Fraction(row["settled"]), "Spliced cumulative balance")
        require(cash == Fraction(account["cash"]) == Fraction(account["remaining_cash"])
                and account["missing"] == account["unresolved"] == "0", "Unsettled case")
        by_case[ident] = {key(r, "flow", True): r["settled"] for r in rows}
        require(len(by_case[ident]) == len(rows), "Duplicate flow inside a case")
    lineage = {}
    for _, feed, fee in CASES[:4]:
        long = by_case["full", feed, fee]
        short = by_case["restart", feed, fee]
        overlap = long.keys() & short.keys()
        require(len(overlap) == len(short), "Restart contributed a nonmatching flow")
        lineage[feed + "|" + fee] = dict(
            full=len(long), restart=len(short), matching_flows=len(overlap),
            distinct_flows=len(long.keys() | short.keys()), misleading_stack=len(long) + len(short),
            different_settled=sum(Fraction(long[k]) != Fraction(short[k]) for k in overlap),
            full_gap_to_100=max(0, 100 - len(long)))
    return lineage


def proof(sales, reviews, accounts, agreement):
    pin(sales, reviews, accounts, agreement)
    lineage = reconcile(sales, reviews, accounts, agreement)
    scopes = {}
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE records (start TEXT, feed TEXT, " +
                   ", ".join(k + " TEXT" for k in FIELDS) + ")")
        db.executemany("INSERT INTO records VALUES (" + ",".join("?" for _ in range(len(FIELDS)+2))
                       + ")", ((r["window"], r["feed"], *(str(Fraction(r[k])) if k in NUMERIC
                                 else r[k] for k in FIELDS)) for r in sales))
        for name in ("all", "full", "restart"):
            subset = [r for r in sales if name == "all" or r["window"] == name]
            slots = [r for r in reviews if name == "all" or r["window"] == name]
            scopes[name] = dict(rows=len(subset), global_keys=counts(db, subset, slots, name, False),
                                with_feed=counts(db, subset, slots, name, True))
    finally:
        db.close()
    collisions = defaultdict(set)
    for r in sales:
        if r["window"] == "full":
            collisions[key(r, "flow")].add((r["feed"], r["micro"]))
    shared = [dict(decision=k[0], symbol=k[1], cases=sorted("|".join(x) for x in hits))
              for k, hits in collisions.items() if len({x[0] for x in hits}) > 1]
    return dict(scopes=scopes, lineage=lineage, same_flow_across_feeds=shared,
                new_restart_flows=sum(row["restart"] - row["matching_flows"]
                                      for row in lineage.values()),
                full_cases_at_100=sum(row["full"] >= 100 for row in lineage.values()),
                false_passes=sum(row["full"] < 100 <= row["misleading_stack"]
                                 for row in lineage.values()),
                fresh_trades=0, live_authority=False)
