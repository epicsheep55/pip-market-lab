"""Freeze the prior original block's leader before checking any new decision."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[2] / "round57"
SEAL = "9afc6d36e7d1e3012ab175e609eb12aa3274c2aa9fa40e4123980bc93c3c26cd"
RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43", "r47", "r49", "r51", "r55")
CASES = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
CUTS = tuple(d + "T00:00Z" for d in ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01"))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def reference():
    raw = (SOURCE / "Seal.json").read_bytes()
    require(sha256(raw).hexdigest() == SEAL, "PIP-418 seal mismatch")
    data = (SOURCE / "Blocks.csv").read_bytes()
    require(sha256(data).hexdigest() == json.loads(raw)["Blocks.csv"], "changed block record")
    index = {}
    for row in csv.DictReader(data.decode("utf-8-sig").splitlines()):
        k = (row["rule"], row["feed"], row["micro"], row["block"])
        require(k not in index and row["missing"] == "0", "duplicate or incomplete block")
        index[k] = row
    require(set(index) == {k + (b,) for k in CASES for b in "ABCD"}, "missing blocks")
    return index


def leader(sales, lower, upper):
    # Look at settlement labels first. Do not read even the symbol of future outcomes.
    by_coin = defaultdict(D)
    count = 0
    latest = ""
    for sale in sales:
        when = sale["exit"]
        if when >= upper:
            break
        if when < lower:
            continue
        credit, debit = D(sale["credit"]), D(sale["debit"])
        require(credit > 0 and debit > 0 and credit - debit == D(sale["net"]), "invalid settlement")
        by_coin[sale["symbol"]] += credit - debit
        latest = when
        count += 1
    gain = max([D(0), *by_coin.values()])
    ties = sorted(coin for coin in by_coin if by_coin[coin] == gain and gain > 0)
    return dict(coin=ties[0] if ties else "", gain=format(gain, "f"), settled_n=count,
                latest_exit=latest, tie_n=len(ties)), dict(by_coin)


def rule_for(decision, leaders):
    require(CUTS[0] <= decision < CUTS[-1], "decision out of scope")
    if decision < CUTS[1]:
        return ""
    block = "B" if decision < CUTS[2] else "C" if decision < CUTS[3] else "D"
    require(leaders[block]["latest_exit"] < decision, "outcome unavailable at decision")
    return leaders[block]["coin"]


def timestamps(rule, sales):
    previous = ""
    for sale in sales:
        decision, entry, exit_time = (sale[f] for f in ("decision", "entry", "exit"))
        for label in (decision, entry, exit_time):
            t = datetime.fromisoformat(label)
            require(not t.minute and t.strftime("%Y-%m-%dT%H:00Z") == label and label.endswith("Z"),
                    "invalid UTC hour")
        d = datetime.fromisoformat(decision)
        require(previous < decision < entry <= exit_time < CUTS[-1] and CUTS[0] <= decision
                and d.hour % 6 == 0 and datetime.fromisoformat(entry) ==
                d + timedelta(hours=2 if rule == "r51" else 1), "out-of-order schedule")
        previous = exit_time


def analyze(cases):
    require(set(cases) == set(CASES), "missing full histories")
    records = reference()
    result = {}
    for key, sales in cases.items():
        timestamps(key[0], sales)
        selections = {}
        for i, block in enumerate("BCD"):
            lower, upper = CUTS[i:i+2]
            expected = records[key + ("ABC"[i],)]
            require(expected["start"] == lower[:10] and expected["end_exclusive"] == upper[:10],
                    "block dates changed")
            selection, totals = leader(sales, lower, upper)
            signed = {k: D(v) for k, v in (s.split("=") for s in expected["signed_coins"].split())}
            require(totals == signed and selection["coin"] == expected["coin"]
                    and D(selection["gain"]) == D(expected["coin_net"])
                    and selection["settled_n"] == int(expected["sales"])
                    and selection["tie_n"] == int(expected["tie_n"]), "prior-block mismatch")
            held = [s for s in sales if s["entry"] < upper <= s["exit"]]
            unpaid = [s for s in sales if s["decision"] < upper <= s["entry"]]
            require(len(held) == int(expected["carry_out"]) and len(unpaid) == int(expected["unpaid_out"]),
                    "mismatched outstanding position")
            selections[block] = selection
        for sale in sales:
            rule_for(sale["decision"], selections)
        result["|".join(key)] = selections
    return result


def check_paths(cases, paths):
    """Compare independently frozen leaders and every original decision to supplied paths."""
    leaders = analyze(cases)
    require(set(paths) == set(cases), "missing filtered path")
    for key, rows in cases.items():
        selections = leaders["|".join(key)]
        expected = [s for s in rows if s["symbol"] != rule_for(s["decision"], selections)]
        require(paths[key]["control"] == rows and paths[key]["skip"] == expected
                and paths[key]["blocked"] == {b: s["coin"] for b, s in selections.items()},
                "retention path used a different leader or altered original sales")
    return True
