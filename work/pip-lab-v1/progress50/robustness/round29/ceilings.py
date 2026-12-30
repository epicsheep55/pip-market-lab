"""PIP-337. Retrospective optimization checks. No nominations or transactions."""
from bisect import bisect_left
from collections import Counter
import csv
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HOME = Path(__file__).resolve().parent
sys.path[:0] = [str(HOME), str(HOME.parent / "round25")]
from opportunities import guard
from stress import decode, pinned, require, source

PRICES = "9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42"
CHECK = "b9d8c4c4ca296ac684da77de0004e45c2cc40fe73a610e28ea991b548f75f990"
CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
OWNERS = ("extension", "median_day", "concentration", "peer_drop", "breadth",
          "drawdown", "critic", "omit_jump", "horizons")
ZERO = D(0)


def module(name):
    require(name in OWNERS, "unknown participant")
    return run_path(str(HOME / name / "module.py"))


def calendar():
    proof = json.loads(pinned(HOME / "Prices.json", PRICES))
    pinned(HOME / "Scope.md", proof["scope"])
    pinned(HOME / "opportunities.py", proof["program"])
    opportunities = decode(pinned(HOME / "Opportunities.csv", proof["table"]))
    require(len(opportunities) == proof["size"] and not proof["missing"] and not proof["unresolved"],
            "incomplete coverage")
    require(Counter(r["origin"] for r in opportunities) == proof["origin"] and
            Counter(r["status"] for r in opportunities) == proof["statuses"], "wrong price census")
    _, _, (accounts, sales, reviews) = source()
    def matched(r):
        return r["mode"] == "daily" and r["signal"] == r["execution"]
    def case(r):
        return r["window"], r["signal"], r["micro"]
    controls = {case(r): r for r in accounts if matched(r)}
    require(set(controls) == set(CASES) and sum(map(matched, accounts)) == len(CASES),
            "missing daily baseline")
    eligible, observed = {k: [] for k in CASES}, {k: [] for k in CASES}
    for r in opportunities:
        if r["status"] == "ok":
            for w in ("full", "restart"):
                if w == "full" or r["decision"] >= "2026-08-01T00:00Z":
                    eligible[w, r["feed"], r["micro"]].append(r)
    for r in sales:
        if matched(r):
            observed[case(r)].append(r)
    for k in CASES:
        ledger, actual = controls[k], observed[k]
        by_time = {r["decision"]: r for r in eligible[k]}
        require(ledger["unresolved"] == ledger["missing"] == "0" and len(by_time) == len(eligible[k])
                and len(actual) == int(ledger["sales"]), "coverage gap")
        cash = D(8)
        for sale in actual:
            priced = by_time[sale["decision"]]
            require(all(priced[f] == sale[f] for f in ("symbol", "entry", "exit", "reason"))
                    and all(D(priced[f]) == D(sale[f]) for f in
                            ("units", "buy", "sell", "debit", "credit", "net", "gross"))
                    and D(sale["cap"]) == D(".62") == min(D(".62"), cash / 10), "changed trade")
            cash += D(sale["net"])
            require(cash == D(sale["settled"]), "daily settlement mismatch")
        require(cash == D(ledger["cash"]), "daily closing cash mismatch")
    return proof, opportunities, reviews, controls, observed, eligible


def frontier(rows):
    """Independent forward solution by exact count and increasing sale time."""
    ordered = sorted(rows, key=lambda x: (x["exit"], x["decision"]))
    ends, prefixes, jumps = [], [[ZERO]], []
    for row in ordered:
        require(row["decision"] < row["entry"] <= row["exit"], "invalid clock")
        j = bisect_left(ends, row["decision"])
        values = prefixes[-1].copy()
        gain = D(row["credit"]) - D(row["debit"])
        for count, net in enumerate(prefixes[j], 1):
            take = net + gain
            if count == len(values):
                values.append(take)
            elif values[count] < take:
                values[count] = take
        prefixes.append(values)
        jumps.append(j)
        ends.append(row["exit"])
    values = prefixes[-1]
    def recover(count):
        i, chosen = len(rows), []
        while count:
            require(i > 0, "missing predecessor")
            if count < len(prefixes[i-1]) and prefixes[i][count] == prefixes[i-1][count]:
                i -= 1
            else:
                chosen.append(ordered[i-1])
                count -= 1
                i = jumps[i-1]
        return chosen[::-1]
    return values, recover


def walk(rows):
    cash = low = D(8)
    without = ZERO
    last = ""
    for row in rows:
        require(last < row["decision"] and D(row["debit"]) <= D(".62") <= cash / 10,
                "non-fundable witness")
        last = row["exit"]
        cash += D(row["net"])
        low = min(low, cash)
        if row["symbol"] != "ZEC":
            without += D(row["net"])
    return dict(n=len(rows), gain=str(cash - 8), after_zec=str(without), low=str(low),
                decisions_sha256=sha256("\n".join(r["decision"] for r in rows).encode()).hexdigest())


def certify(rows, full, exclude, net, quota, count):
    pool = [r for r in rows if not exclude or r["symbol"] != "ZEC"]
    frontier_values, recover = frontier(pool)
    maximum = len(frontier_values) - 1
    require(maximum == count and max(frontier_values) == D(net), "optimum disagreement")
    required = 100 if full else 0
    require((quota is not None) == (full and maximum >= 100), "quota feasibility")
    if quota is not None:
        require(max(frontier_values[100:]) == D(quota), "count optimum disagreement")
    win = max((i for i, amount in enumerate(frontier_values) if amount > 0), default=0)
    choice = max(range(required, maximum+1), key=frontier_values.__getitem__)
    out = {}
    for label, n in (("optimum", choice), ("maximum_count", maximum), ("profitable_count", win)):
        out[label] = walk(recover(n))
        require(D(out[label]["gain"]) == frontier_values[n], "path gain mismatch")
    out["profitable_count_bound"] = (max(frontier_values) <= D("1.80") or win == maximum)
    if not full:
        # The last positive count is useful only if the next larger count has no
        # positive outcome. Check both sides by a backwards integer calculation.
        independent = module("critic")
        items, places = independent["_prepare"](pool)
        for n in (win, win + 1):
            expected = max(frontier_values[n:], default=None)
            given = independent["_ceiling"](items, n)[1]
            require((expected is None and given is None) or
                    (expected is not None and given is not None and expected * 10**places == given),
                    "profitable-count check")
        next_gain = max(frontier_values[win+1:], default=None)
        out["gain_at_or_above_next_count"] = None if next_gain is None else str(next_gain)
    return out


def compare(k, controls, actual, eligible, diag):
    w, feed, charge = k
    name = "|".join(k)
    full = w == "full"
    cov, fees, delete, count, paths, critic, funded = (
        diag[o][name] for o in ("extension", "concentration", "peer_drop", "breadth",
                                "drawdown", "critic", "omit_jump"))
    require(len(eligible) == cov["eligible"] == fees["checked"]
            and len(actual) == cov["bought"] == delete["sales"], "invalid eligibility census")
    base, passive = D(controls["cash"]) - 8, D(controls["passive"]) - 8
    require(base == D(delete["recorded_net"]), "baseline changed")
    target = max(ZERO, base, passive)
    result = dict(window=w, feed=feed, micro=charge, daily_net=str(base), passive_net=str(passive),
                  recorded=len(actual), eligible=len(eligible), formerly_busy=cov["blocked_eligible"])
    comparison = {}
    for label, direct, pool in (("all", "net", "count"), ("no_zec", "no_zec", "count_no_zec")):
        exclude = label == "no_zec"
        best, proof = paths[label], funded[label]
        require(D(best["net"]) == D(critic[direct]) and count[pool] == critic[pool],
                "independent pricing or count disagreement")
        require(proof["path"]["full_terms_verified"], "unfunded unrestricted schedule")
        if full:
            require(D(best["net100"]) == D(critic[direct + "100"]) and
                    proof["path100"]["conditional_tight"], "unproven 100-sale maximum")
        else:
            require(best["net100"] is critic[direct + "100"] is None, "restart minimum")
        choice = "100" if full else ""
        limit = delete["no_zec_sales" if exclude else "sales"]
        original = certify(actual, full, exclude, delete[direct], delete[direct+"100"], limit)
        freed = certify(eligible, full, exclude, best["net"], best["net100"], count[pool])
        comparison[label] = dict(deletion=original, freed=freed)
        amount = D(best["net" + choice])
        require(amount >= D(delete[direct + choice]), "unexplained decrease after freeing slots")
        for method, audit in (("deletion", original), ("freed", freed)):
            selected = audit["optimum"]
            audit["beats_all_controls"] = D(selected["gain"]) > target
            audit["positive_after_zec"] = D(selected["after_zec"]) > 0
            audit["joint_witness"] = audit["beats_all_controls"] and audit["positive_after_zec"]
        suffix = "_no_zec" if exclude else ""
        result["max_count"+suffix] = count[pool]
        result["delete"+suffix] = delete[direct + choice]
        result["freed"+suffix] = str(amount)
        result["freed_count"+suffix] = freed["optimum"]["n"]
        result["freed_vs_daily"+suffix] = str(amount-base)
        if not exclude:
            result["delete_after_zec"] = original["optimum"]["after_zec"]
            result["freed_after_zec"] = freed["optimum"]["after_zec"]
            result["delete_joint"] = original["joint_witness"]
            result["freed_joint"] = freed["joint_witness"]
        if not full:
            require(freed["profitable_count_bound"], "unverified restart profitable count")
            result["profitable_count"+suffix] = freed["profitable_count"]["n"]
        else:
            result["profitable_count"+suffix] = ""
    return result, comparison


def check(reprice=False):
    prices, appointments, reviews, controls, observed, eligible = calendar()
    independent = json.loads(pinned(HOME / "median_day/Check.json", CHECK))
    require(independent["checked"] == prices["origin"]["new"], "unchecked new terms")
    if reprice:
        require(module("median_day")["analyze"](appointments) == independent, "price mismatch")
    diag = {"median_day": independent}
    for owner in OWNERS:
        if owner == "median_day":
            continue
        fn = module(owner)["analyze"]
        if owner == "peer_drop":
            report = fn(observed)
        elif owner == "extension":
            report = fn(appointments, reviews)
        elif owner == "omit_jump":
            report = fn(eligible, diag["drawdown"])
        else:
            report = fn(eligible)
        diag[owner] = report
    require(diag["horizons"]["passed"] and diag["horizons"]["fresh"] == 0, "restart overlap")
    rows, witnesses = [], {}
    for k in CASES:
        row, verification = compare(k, controls[k], observed[k], eligible[k], diag)
        witnesses["|".join(k)] = verification
        rows.append(row)
    # Keep the hindsight selection out of nomination files. Reproduction regenerates the proof.
    diag.pop("drawdown")
    return rows, dict(prices=PRICES, check=CHECK, source=prices["inputs"]["source/Agreement.json"],
                      minimum_sales=dict(full=100, restart=None), oracle=True, live_eligible=False,
                      new_forward_sales=0, units="net USD above 8", diagnostics=diag, checks=witnesses)


def publish(rows, report, record=False):
    writer = StringIO(newline="")
    out = csv.DictWriter(writer, fieldnames=list(rows[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    files = {"Ceilings.csv": writer.getvalue(),
             "Checks.json": json.dumps(report, sort_keys=True, indent=2, allow_nan=False)+"\n"}
    if record:
        require(not any((HOME / f).exists() for f in files), "preserve prior evidence")
    for name, text in files.items():
        body = text.encode()
        if record:
            with (HOME / name).open("xb") as f:
                f.write(body)
        require((HOME / name).read_bytes() == body, "evidence mismatch "+name)
        print(name, sha256(body).hexdigest())


if __name__ == "__main__":
    guard()
    require(sys.argv[1:] in (["record"], ["verify"]), "expected record or verify")
    publish(*check(), record=sys.argv[1] == "record")
