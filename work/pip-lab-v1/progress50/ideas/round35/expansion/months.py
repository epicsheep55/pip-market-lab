"""PIP-351. Reconcile released settlements and repeated purchases, without pricing."""
import argparse
import csv
import hashlib
import runpy
from decimal import Decimal as D, localcontext
from pathlib import Path


OUT = Path(__file__).resolve().parent
TRIAL = OUT.parent
BASE = OUT.parents[1] / "round29/expansion/months.py"
if hashlib.sha256(BASE.read_bytes()).hexdigest() != "0d5145bf3d65d4856f857fd26abcd1ecd9949027a5d06d7736a0e7af369e0be5":
    raise ValueError("prior calendar checker changed")
lib = runpy.run_path(str(BASE))
require, utc, hour = lib["require"], lib["utc"], lib["HOUR"]
original, cases = lib["SOURCE"], lib["CASES"]
reset, end = lib["bounds"]("restart")
REASONS = ("early", "stop", "time")
FIELDS = "study feed micro decision symbol full_status restart_status full_exit restart_exit difference".split()


def check_clock(lot, early_allowed):
    d, entry, sale = (utc(lot[k]) for k in ("decision", "entry", "exit"))
    require(entry == d + hour, "entry not D+1")
    require(d + 25 * hour < end, "purchase outside unchanged daily horizon")
    require((sale - entry) % hour == 0 * hour, "sale off hourly clock")
    kind = lot["reason"]
    if kind == "early":
        require(early_allowed and sale == d + 8 * hour, "early exit not D+8")
    elif kind == "stop":
        require(entry <= sale < entry + 24 * hour, "stop outside active hours")
    else:
        require(kind == "time" and sale == d + 25 * hour, "daily exit not D+25")


def calendar(case, account, reviews, sales, early_allowed):
    months, totals = lib["attribute"](case[0], account, reviews, sales)
    for p in [*months.values(), totals]:
        for kind in REASONS:
            p[kind] = 0
            p[kind + "_net"] = D(0)
    for row in sales:
        check_clock(row, early_allowed)
        kind = row["reason"]
        for p in (months[lib["label"](utc(row["exit"]))], totals):
            p[kind] += 1
            p[kind + "_net"] += D(row["net"])
    for p in [*months.values(), totals]:
        require(sum(p[k] for k in REASONS) == p["sales"], "sale counts")
        require(sum(p[k + "_net"] for k in REASONS) == p["net"], "settled exit amounts")
    return months, totals


def exact(a, b):
    return (all(a[k] == b[k] for k in ("decision", "symbol", "entry", "exit", "reason"))
            and all(D(a[k]) == D(b[k]) for k in
                    ("units", "buy", "sell", "debit", "credit", "gross", "net", "cap")))


def compare(study, feed, micro, full_reviews, restart_reviews, full_sales, restart_sales):
    require(len(full_reviews) == 1948 and len(restart_reviews) == 488, "review clocks")
    tag = dict(study=study, feed=feed, micro=micro)
    left = {r["decision"]: r for r in full_sales if utc(r["decision"]) >= reset}
    right = {r["decision"]: r for r in restart_sales}
    carry = [r for r in full_sales if utc(r["entry"]) < reset <= utc(r["exit"])]
    require(len(carry) <= 1, "simultaneous positions")
    carried = sum((D(r["debit"]) for r in carry), D(0))
    carried_net = sum((D(r["net"]) for r in carry), D(0))
    full_net = sum((D(r["net"]) for r in full_sales if utc(r["exit"]) >= reset), D(0))
    restart_net = sum((D(r["net"]) for r in restart_sales), D(0))
    summary = dict(tag, reviews=488, signals=0, same_status=0, full_purchases=len(left),
                   restart_purchases=len(right), identical=0, different_terms=0, full_only=0,
                   restart_only=0, carry_in_debit=carried, carry_in_net=carried_net,
                   full_net=full_net, restart_net=restart_net, restart_minus_full=restart_net-full_net)
    changes = []
    if carry:
        q = carry[0]
        changes.append(dict(tag, decision=q["decision"], symbol=q["symbol"], full_status="bought",
                            restart_status="", full_exit=q["exit"], restart_exit="", difference="carry_in"))
    difference = -carried_net
    for i, (a, b) in enumerate(zip(full_reviews[-488:], restart_reviews, strict=True)):
        d = a["decision"]
        require(d == b["decision"] and utc(d) == reset + 6 * i * hour, "overlap timestamp")
        require(a["symbol"] == b["symbol"], "nomination reset mismatch")
        summary["signals"] += bool(a["symbol"])
        same_status = a["status"] == b["status"]
        summary["same_status"] += same_status
        first, second = left.get(d), right.get(d)
        require((first is not None) == (a["status"] == "bought"), "full review mismatch")
        require((second is not None) == (b["status"] == "bought"), "restart review mismatch")
        if first and second:
            kind = "identical" if exact(first, second) else "different_terms"
            summary[kind] += 1
            if kind == "identical":
                continue
        elif first or second:
            kind = "full_only" if first else "restart_only"
            summary[kind] += 1
        elif same_status:
            continue
        else:
            kind = "status_only"
        difference += (D(second["net"]) if second else 0) - (D(first["net"]) if first else 0)
        changes.append(dict(tag, decision=d, symbol=a["symbol"], full_status=a["status"],
                            restart_status=b["status"], full_exit=first["exit"] if first else "",
                            restart_exit=second["exit"] if second else "", difference=kind))
    common = summary["identical"] + summary["different_terms"]
    require(common + summary["full_only"] == len(left), "full count")
    require(common + summary["restart_only"] == len(right), "restart count")
    require(difference == summary["restart_minus_full"], "calendar cash difference")
    return summary, changes


def report(release):
    lib["verify"](original, "Receipt.json", lib["SOURCE_HASH"])
    lib["verify"](TRIAL, "Agreement.json", release)
    accounts, reviews, sales = [
        {side: lib["groups"](folder, name + ".csv") for side, folder in (("old", original), ("new", TRIAL))}
        for name in ("Accounts", "Reviews", "Sales")]
    monthly, totals, overlap, differences = [], [], [], []
    for case in cases:
        window, feed, micro = case
        key = dict(window=window, feed=feed, micro=micro)
        for a, b in zip(reviews["old"][case], reviews["new"][case], strict=True):
            require((a["decision"], a["symbol"]) == (b["decision"], b["symbol"]), "control nomination")
        outputs = {}
        for side in ("old", "new"):
            account, = accounts[side][case]
            outputs[side] = calendar(case, account, reviews[side][case], sales[side][case], side == "new")
            if window == "restart":
                whole = ("full", feed, micro)
                row, changed = compare(side, feed, micro, reviews[side][whole], reviews[side][case],
                                       sales[side][whole], sales[side][case])
                overlap.append(row)
                differences.extend(changed)
        before, baseline = outputs["old"]
        after, new = outputs["new"]
        require(D(accounts["new"][case][0]["control"]) == baseline["cash"], "matched daily control")
        rows = [lib["paired"](dict(key, month=m), p, after[m]) for m, p in before.items()]
        total = lib["paired"](key, baseline, new)
        require(sum(p["delta_net"] for p in rows) == total["delta_net"], "calendar sum")
        monthly.extend(rows)
        totals.append(total)
    require((len(monthly), len(totals), len(overlap)) == (80, 8, 8), "paired comparisons")
    outputs = (("Monthly.csv", monthly), ("Totals.csv", totals),
               ("Overlap.csv", overlap), ("Differences.csv", differences))
    require(all(not (OUT / name).exists() for name, _ in outputs), "preserve prior output")
    for name, table in outputs:
        with (OUT / name).open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(table[0]) if table else FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
        print(name, len(table), hashlib.sha256((OUT / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agreement", required=True)
    args = parser.parse_args()
    with localcontext() as ctx:
        ctx.prec = 80
        report(args.agreement)
