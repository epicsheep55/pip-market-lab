"""PIP-433. Compare the completed 24-hour and 48-hour ledgers without repricing.

R51 header "delayed" now refers to the scheduled exit only. Both enter at D+1.
Based on R59 expansion/audit.py, SHA-256
6668595efdd34ed01a517407a19d49069eaecc33c048963965fdc181666df064.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path


OUT = Path(__file__).resolve().parent
DELAY = OUT.parent
BASE = OUT.parents[1] / "round47"
LONG = OUT.parents[1] / "round59"
LONG_RELEASE = "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3"
LONG_AGREEMENT = "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
PLAN = "036125ec1be1746d63de685d5a8964c9dd6177da53c6505b16b1fa7bbe98f994"
BASE_RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
BASE_AGREEMENT = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
PICKS = "a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7"
COINS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
STATUS = ("blank", "busy", "late", "close", "open", "bought")
CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
H = timedelta(hours=1)
LIMIT = D(".62")
DIFF = ("window feed micro decision symbol original delayed funding cause root_decision root_cause depth "
        "original_free delayed_free original_cap delayed_cap original_blocker original_held original_exit "
        "delayed_blocker delayed_held delayed_exit earlier_release_of_shared original_sale delayed_sale").split()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def utc(t):
    value = datetime.fromisoformat(t)
    require(value.utcoffset() == timedelta(0) and not (value.minute or value.second or value.microsecond), "UTC hour")
    return value


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def verify(path, digest):
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == digest, path.name)


def verify_ledger(folder, expected):
    receipt = folder / "Agreement.json"
    verify(receipt, expected)
    checks = json.loads(receipt.read_bytes())["files"]
    for name in ("Accounts.csv", "Reviews.csv", "Sales.csv"):
        verify(folder / name, checks[name])


def groups(folder, name):
    result = {case: [] for case in CASES}
    with (folder / name).open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            result[r["window"], r["feed"], r["micro"]].append(r)
    return result


def clocks(window):
    first = datetime({"full": 2025, "restart": 2026}[window], 8, 1, tzinfo=timezone.utc)
    return [stamp(first + i*6*H) for i in range((END-first)//(6*H))]


def share(value, total):
    return (100 * D(value) / total).quantize(D(".000000001")) if total else ""


def trace(reviews, sales, account, hold, end):
    """Free cash excludes unsettled proceeds all the way through the exit review."""
    require(hold in (24, 48), "fixed hold")
    require(int(account["missing"]) == int(account["unresolved"]) == 0, "missing or unresolved, withhold")
    require(D(account.get("outstanding_debit", "0")) == 0 and not account.get("problem"), "unsettled, withhold")
    require(len(sales) == int(account["sales"]), "sale count")
    cash, active, cursor, previous = D(8), None, 0, None
    summary = {coin: dict(nominated=0, busy=0, late=0, close=0, open=0, bought=0, debit=D(0), net=D(0))
               for coin in COINS}
    status = Counter()
    snapshots = {}
    funded = {}
    for row in reviews:
        text, symbol, state = row["decision"], row["symbol"], row["status"]
        d = utc(text)
        require(d.hour % 6 == 0 and (previous is None or d == previous+6*H) and d < end, "review clock")
        previous = d
        require(state in STATUS and (not symbol or symbol in COINS), "review status")
        if active and utc(active["exit"]) < d:
            cash += D(active["credit"])
            require(cash == D(active["settled"]), "released balance")
            active = None
        cap = min(LIMIT, cash / 10)
        snapshots[text] = (symbol, state, cash, cap, active)
        status[state] += 1
        if not symbol:
            require(state == "blank", "blank priority")
            continue
        expected = ("busy",) if active else ("late",) if d + (1 + hold)*H >= end else ("close", "open", "bought")
        require(state in expected, ("priority", text, expected, state))
        item = summary[symbol]
        item["nominated"] += 1
        item[state] += 1
        if state != "bought":
            continue
        require(cursor < len(sales), "missing settlement")
        active = sales[cursor]
        cursor += 1
        require((active["decision"], active["symbol"]) == (text, symbol), "sale join")
        entry, sold = utc(active["entry"]), utc(active["exit"])
        require(entry == d + H and entry <= sold < end, "entry and exit clocks")
        require((active["reason"] == "time" and sold == entry + hold*H) or
                (active["reason"] == "stop" and sold < entry + hold*H), "sale timing")
        debit, credit, net = (D(active[k]) for k in ("debit", "credit", "net"))
        require(D(active["cap"]) == cap and D(".42") <= debit <= cap, "ticket")
        require(net == credit - debit, "cash identity")
        cash -= debit
        item["net"] += net
        item["debit"] += debit
        funded[text] = active
    if active:
        cash += D(active["credit"])
        require(cash == D(active["settled"]), "last release")
    require(cursor == len(sales) and cash == D(account["cash"]), "ledger reconciliation")
    require(cash == 8 + sum(r["net"] for r in summary.values()), "coin net")
    require(all(int(account["refused_" + k]) == status[k] for k in ("close", "open")), "size refusals")
    count = len(reviews) - status["blank"]
    total_debit = sum(r["debit"] for r in summary.values())
    for item in summary.values():
        item["nomination_pct"] = share(item["nominated"], count)
        item["bought_pct"] = share(item["bought"], cursor)
        item["debit_pct"] = share(item["debit"], total_debit)
    admitted = [snap[3] for snap in snapshots.values() if snap[1] in ("close", "open", "bought")]
    free = [snap[2] for snap in snapshots.values() if snap[1] in ("close", "open", "bought")]
    stages = dict(nominations=count, **{s: status[s] for s in STATUS},
                  reached_close=len(admitted), reached_open=status["open"]+cursor, missing=0, unresolved=0,
                  minimum_free_at_sizing=min(free, default=""), reduced_caps=sum(c < LIMIT for c in admitted),
                  debit=total_debit, funded_coins=sum(bool(r["bought"]) for r in summary.values()))
    return snapshots, funded, stages, summary


def link(text, a, b, before, after, changed):
    """Classify the observed reason. Never infer an unobserved fill on a busy review."""
    sa, sb = a[1], b[1]
    kind, cause, root, depth, earlier = "status_only", "", text, 0, ""
    if sa == "bought":
        kind = "lost"
    elif sb == "bought":
        kind = "gained"
    if "busy" in (sa, sb):
        owner, opposite = (a[4], after) if sa == "busy" else (b[4], before)
        prior = owner["decision"]
        require(utc(prior) < utc(text), "blocking purchase must be earlier")
        if prior in opposite:
            other = opposite[prior]
            require(utc(other["exit"]) < utc(text) <= utc(owner["exit"]), "control did not release first")
            cause = "shared_stop" if "stop" in (other["reason"], owner["reason"]) else "shared_expiry"
            earlier, root, depth, origin = other["exit"], prior, 1, cause
        else:
            parent = changed[prior]
            require(parent["funding"] in ("lost", "gained"), "unlinked occupancy")
            cause, root = "one_sided_holding", parent["root_decision"]
            depth, origin = parent["depth"] + 1, parent["root_cause"]
    else:
        if "late" in (sa, sb):
            cause = "horizon"
        elif "close" in (sa, sb):
            require(a[3] != b[3], "same prior close and cap, contrary close outcomes")
            cause = "close_cap_difference"
        else:
            require({sa, sb} == {"bought", "open"}, "unexpected direct change")
            require(a[3] != b[3], "identical entry and cap, contrary open outcomes")
            cause = "entry_and_cap_difference"
        origin = cause
    result = dict(decision=text, symbol=a[0], original=sa, delayed=sb, funding=kind, cause=cause,
                  root_decision=root, root_cause=origin, depth=depth, earlier_release_of_shared=earlier)
    for side, snap, purchases in (("original", a, before), ("delayed", b, after)):
        held = snap[4] or {}
        result[side + "_free"] = snap[2]
        result[side + "_cap"] = snap[3] if snap[1] in ("close", "open", "bought") else ""
        result[side + "_blocker"] = held.get("decision", "")
        result[side + "_held"] = held.get("symbol", "")
        result[side + "_exit"] = held.get("exit", "")
        result[side + "_sale"] = purchases.get(text, {}).get("exit", "")
    return result


def pair(identity, x, y):
    result = dict(identity)
    for name, values in (("original", x), ("delayed", y)):
        result.update({name+"_"+k: v for k, v in values.items()})
    return result


def compare(identity, old, new):
    original, before, stage_a, coins_a = old
    delayed, after, stage_b, coins_b = new
    require(list(original) == list(delayed), "review calendar mismatch")
    changes, transitions = {}, Counter()
    for d, a in original.items():
        b = delayed[d]
        require(a[0] == b[0], "nomination change")
        transitions[a[1], b[1]] += 1
        if a[1] != b[1]:
            changes[d] = link(d, a, b, before, after, changes)
    summary = pair(identity, stage_a, stage_b)
    shared = before.keys() & after.keys()
    for key in shared:
        x, y = before[key], after[key]
        require(x["entry"] == y["entry"] and D(x["buy"]) == D(y["buy"]), "shared buy")
        if D(x["cap"]) == D(y["cap"]):
            require(D(x["units"]) == D(y["units"]) and D(x["debit"]) == D(y["debit"]),
                    "same cap and appointment, contrary purchase")
        # The stop-low clocks are identical up to the original scheduled sale.
        if x["reason"] == "stop":
            require(y["reason"] == "stop" and y["exit"] == x["exit"] and D(y["sell"]) == D(x["sell"]),
                    "shared early stop changed")
        require(utc(y["exit"]) >= utc(x["exit"]), "shared 48-hour exit earlier")
    summary.update(reviews=len(original), unchanged=len(original)-len(changes), changed=len(changes),
                   shared=len(shared), lost=len(before)-len(shared), gained=len(after)-len(shared),
                   occupancy_changed=sum((a == "busy") != (b == "busy")
                                         for a, b in ((r["original"], r["delayed"]) for r in changes.values())),
                   max_depth=max((r["depth"] for r in changes.values()), default=0))
    for effect in ("lost", "gained", "status_only"):
        events = [r for r in changes.values() if r["funding"] == effect]
        for group, predicate in (("direct", lambda v: v["depth"] == 0),
                                 ("shared_exit", lambda v: v["cause"] in ("shared_stop", "shared_expiry")),
                                 ("cascade", lambda v: v["cause"] == "one_sided_holding")):
            summary[effect+"_"+group] = sum(predicate(r) for r in events)
        require(sum(summary[effect+"_"+part] for part in ("direct", "shared_exit", "cascade")) == len(events),
                "causal partition")
        if effect != "status_only":
            require(summary[effect] == len(events), "funded attribution")
    matrix = [dict(identity, original=x, delayed=y, reviews=transitions[x, y])
              for x, y in product(STATUS, repeat=2)]
    for s in STATUS:
        require(sum(transitions[s, k] for k in STATUS) == stage_a[s], "matrix row")
        require(sum(transitions[k, s] for k in STATUS) == stage_b[s], "matrix column")
    details = [dict(identity, **r) for r in changes.values()]
    coins = []
    for s in COINS:
        common = sum(before[d]["symbol"] == s for d in shared)
        row = pair(dict(identity, symbol=s), coins_a[s], coins_b[s])
        row.update(shared=common, lost=coins_a[s]["bought"]-common, gained=coins_b[s]["bought"]-common)
        coins.append(row)
    return summary, matrix, details, coins


def exposure(audited, account, micro, hours):
    """Count elapsed time. A stop in the entry hour contributes 0 to 1 hour."""
    _, funded, stages, _ = audited
    stops = low = 0
    gross, net, debit = D(0), D(0), D(0)
    fee = D(micro) / 1_000_000
    for row in funded.values():
        low += (utc(row["exit"])-utc(row["entry"])) // H
        stops += int(row["reason"] == "stop")
        principal = D(row["units"]) * D(row["buy"])
        require(D(".42") <= principal and principal * D("1.001") + fee == D(row["debit"]), "purchase")
        require(D(row["units"]) * D(row["sell"]) * D(".999") - fee == D(row["credit"]), "sale")
        require(D(row["gross"]) >= D(row["net"]), "negative trading cost")
        gross += D(row["gross"])
        net += D(row["net"])
        debit += D(row["debit"])
    require(debit == stages["debit"] and len(funded) == stages["bought"], "turnover")
    require(stops == int(account["stops"]) and low + stops <= hours, "holding durations")
    require(gross == D(account["gross"]) and gross-net == D(account["cost"]), "reported costs")
    require(D(8) + net == D(account["cash"]), "after cost")
    return dict(sales=len(funded), debit=debit, stops=stops, time_exits=len(funded)-stops,
                hours_low=low, hours_high=low+stops, gross=gross, costs=gross-net, net=net)


def turnover(identity, metrics, audits):
    old, new = metrics
    row = pair(identity, old, new)
    for field in ("sales", "debit", "gross", "net"):
        row[field+"_change"] = new[field]-old[field]
    row["cost_saving"] = old["costs"]-new["costs"]
    require(row["gross_change"] + row["cost_saving"] == row["net_change"], "cost reconciliation")
    row["hours_change_low"] = new["hours_low"] - old["hours_high"]
    row["hours_change_high"] = new["hours_high"] - old["hours_low"]
    a, b = audits
    row["both_busy_different_purchase"] = sum(
        x[1] == y[1] == "busy" and x[4]["decision"] != y[4]["decision"]
        for x, y in zip(a[0].values(), b[0].values(), strict=True))
    return row


def pair72(identity, short, long, reviews, account):
    """Forward 48h to 72h comparison of funded appointment sets only."""
    require(int(account["missing"]) == int(account["unresolved"]) == 0 and
            not account.get("problem") and D(account.get("outstanding_debit", "0")) == 0, "withhold 72h")
    require(len(long) == int(account["sales"]), "72h sale count")
    expected = set()
    for (d, (name, *_)), r in zip(short[0].items(), reviews, strict=True):
        require(d == r["decision"] and r["symbol"] == name, "72h nomination change")
        if r["status"] == "bought":
            expected.add((d, name))
    left = {(d, lot["symbol"]) for d, lot in short[1].items()}
    right = {(lot["decision"], lot["symbol"]) for lot in long}
    require(len(right) == len(long) and right == expected, "72h sales and purchases")
    require(len(left) == short[2]["bought"], "48h purchases")
    common, removed, added = len(left & right), len(left-right), len(right-left)
    require(common + removed == len(left) and common + added == len(right), "set counts")
    return dict(identity, sales48=len(left), sales72=len(right), shared=common,
                removed=removed, added=added)


def report(digest):
    verify(DELAY/"Plan.md", PLAN)
    verify(BASE/"Release.json", BASE_RELEASE)
    verify(BASE/"breadth/Choices.csv", PICKS)
    verify_ledger(BASE, BASE_AGREEMENT)
    verify_ledger(DELAY, digest)
    verify(LONG/"Release.json", LONG_RELEASE)
    verify_ledger(LONG, LONG_AGREEMENT)
    long_accounts, long_reviews, long_sales = (groups(LONG, name) for name in
        ("Accounts.csv", "Reviews.csv", "Sales.csv"))
    with (BASE/"breadth/Choices.csv").open(encoding="utf-8-sig", newline="") as f:
        picks = list(csv.DictReader(f))
    require(len(picks) == 1948, "choice count")
    bundles = [[groups(root, name) for name in ("Accounts.csv", "Reviews.csv", "Sales.csv")]
               for root in (BASE, DELAY)]
    tables = ([], [], [], [], [], [])
    for case in CASES:
        window, feed, micro = case
        identity = dict(window=window, feed=feed, micro=micro)
        clock = clocks(window)
        audits = []
        metrics = []
        for hold, (accounts, reviews, sales) in zip((24, 48), bundles, strict=True):
            account, = accounts.pop(case)
            history = reviews.pop(case)
            for r, d, choice in zip(history, clock, picks[-len(clock):], strict=True):
                require(r["decision"] == d == choice["decision"] and r["symbol"] == choice[feed],
                        "locked schedule")
            audited = trace(history, sales.pop(case), account, hold, END)
            audits.append(audited)
            metrics.append(exposure(audited, account, micro, len(clock)*6))
        summary, matrix, diff, coins = compare(identity, *audits)
        tables[0].append(summary)
        tables[1].extend(matrix)
        tables[2].extend(diff)
        tables[3].extend(coins)
        tables[4].append(turnover(identity, metrics, audits))
        long_account, = long_accounts.pop(case)
        tables[5].append(pair72(identity, audits[1], long_sales.pop(case), long_reviews.pop(case), long_account))
    require((len(tables[0]), len(tables[1]), len(tables[3])) == (8, 288, 56), "case count")
    names = ("Funnel.csv", "Transitions.csv", "Displacements.csv", "Coins.csv", "Turnover.csv", "Pair72.csv")
    require(not any((OUT/name).exists() for name in names), "preserve existing outputs")
    for name, rows in zip(names, tables, strict=True):
        with (OUT/name).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=DIFF if name == "Displacements.csv" else list(rows[0]),
                                    lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        print(name, len(rows), hashlib.sha256((OUT/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agreement", required=True)
    with localcontext() as ctx:
        ctx.prec = 80
        report(parser.parse_args().agreement)
