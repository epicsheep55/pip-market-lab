"""PIP-343. Compare already-recorded UTC months and overlapping decisions only."""
import argparse
import csv
import hashlib
import json
import runpy
from decimal import Decimal as D, localcontext
from pathlib import Path


OUT = Path(__file__).resolve().parent
TRIAL = OUT.parent
ORIGINAL = OUT.parents[2] / "source"
BASE = OUT.parents[1] / "round29/expansion/months.py"
BASE_HASH = "0d5145bf3d65d4856f857fd26abcd1ecd9949027a5d06d7736a0e7af369e0be5"
if hashlib.sha256(BASE.read_bytes()).hexdigest() != BASE_HASH:
    raise ValueError("previous calendar checker changed")
lib = runpy.run_path(str(BASE))
require, utc, hour = lib["require"], lib["utc"], lib["HOUR"]
cases = lib["CASES"]
start, end = lib["bounds"]("restart")
cut = start + 672 * hour
PHASES = (("first_28d", start, cut), ("after_28d", cut, end))
MONEY = ("units", "buy", "sell", "debit", "credit", "net", "gross", "cap")
DIFF_FIELDS = "feed micro phase decision full_symbol restart_symbol full_status restart_status cause".split()


def exact_match(a, b):
    # Cash differs between the accounts. Compare the actual lot and settlement flows.
    return (all(a[k] == b[k] for k in ("decision", "symbol", "entry", "exit", "reason"))
            and all(D(a[k]) == D(b[k]) for k in MONEY))


def overlap(feed, micro, full_rows, restart_rows, full_lots, restart_lots):
    first = {r["decision"]: r for r in full_lots}
    second = {r["decision"]: r for r in restart_lots}
    require(len(first) == len(full_lots) and len(second) == len(restart_lots), "duplicated purchase")
    require(len(full_rows) == 1948 and len(restart_rows) == 488, "incomplete review timeline")
    joined = list(zip(full_rows[-488:], restart_rows, strict=True))
    differences, summary = [], []
    for phase, left, right in PHASES:
        row = dict(feed=feed, micro=micro, phase=phase, reviews=0, both_blank=0, same_pick=0,
                   full_pick_only=0, restart_pick_only=0, full_buys=0, restart_buys=0,
                   identical_lots=0, full_buy_only=0, restart_buy_only=0,
                   exclusive_changed_pick=0, exclusive_same_pick_busy=0, exclusive_other=0,
                   neither_bought=0, last_pick_difference="", last_purchase_difference="")
        for i, (f, r) in enumerate(joined):
            stamp = f["decision"]
            when = utc(stamp)
            require(stamp == r["decision"] and when == start + i * 6 * hour, "review mismatch")
            if not left <= when < right:
                continue
            row["reviews"] += 1
            fs, rs = f["symbol"], r["symbol"]
            require(not fs or not rs or fs == rs, "cross-symbol conflict on the same feed")
            changed = fs != rs
            if changed:
                row["full_pick_only" if fs else "restart_pick_only"] += 1
                row["last_pick_difference"] = stamp
            else:
                row["same_pick" if fs else "both_blank"] += 1
            a, b = first.get(stamp), second.get(stamp)
            require((a is not None) == (f["status"] == "bought"), "full funded decision")
            require((b is not None) == (r["status"] == "bought"), "restart funded decision")
            row["full_buys"] += int(a is not None)
            row["restart_buys"] += int(b is not None)
            cause = "changed_pick" if changed else "status_only"
            if a and b:
                require(not changed and exact_match(a, b), "shared purchase terms disagree")
                row["identical_lots"] += 1
            elif a or b:
                row["last_purchase_difference"] = stamp
                row["full_buy_only" if a else "restart_buy_only"] += 1
                if not changed:
                    cause = "same_pick_busy" if (r if a else f)["status"] == "busy" else "other"
                row["exclusive_" + cause] += 1
            else:
                row["neither_bought"] += 1
            if changed or f["status"] != r["status"]:
                differences.append(dict(feed=feed, micro=micro, phase=phase, decision=stamp,
                    full_symbol=fs, restart_symbol=rs, full_status=f["status"], restart_status=r["status"],
                    cause=cause))
        n = int((right - left) / (6 * hour))
        require(n == row["reviews"] == sum(row[k] for k in
                ("both_blank", "same_pick", "full_pick_only", "restart_pick_only")), "signal partition")
        unique = row["full_buy_only"] + row["restart_buy_only"]
        require(n == unique + row["identical_lots"] + row["neither_bought"], "purchase partition")
        require(unique == sum(row[k] for k in
                ("exclusive_changed_pick", "exclusive_same_pick_busy", "exclusive_other")), "causes")
        summary.append(row)
    require(sum(r["restart_buys"] for r in summary) == len(restart_lots), "restart sales")
    require(sum(r["full_buys"] for r in summary) == sum(utc(s) >= start for s in first), "full sales")
    return summary, differences


def choices(relative, expected):
    path = (TRIAL / relative).resolve()
    require(path.is_relative_to(TRIAL) and path.name == "Choices.csv", "released schedule only")
    require(hashlib.sha256(path.read_bytes()).hexdigest() == expected, "choices digest")
    grouped = {"full": [], "restart": []}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            grouped[row["window"]].append(row)
    require(len(grouped["full"]) == 1948 and len(grouped["restart"]) == 488, "choice counts")
    return grouped


def report(release, schedule, relative):
    lib["verify"](ORIGINAL, "Receipt.json", lib["SOURCE_HASH"])
    lib["verify"](TRIAL, "Agreement.json", release)
    selected = choices(relative, schedule)
    old = lib["read"](ORIGINAL)
    accounts, reviews, sales = [lib["groups"](TRIAL, name + ".csv")
                                 for name in ("Accounts", "Reviews", "Sales")]
    monthly, totals, shared, differences = [], [], [], []
    for case in cases:
        window, feed, micro = case
        identity = dict(window=window, feed=feed, micro=micro)
        account, = accounts[case]
        for r, s in zip(reviews[case], selected[window], strict=True):
            require((r["decision"], r["symbol"]) == (s["decision"], s[feed]), "schedule mismatch")
        before, original = old[case]
        after, new = lib["attribute"](window, account, reviews[case], sales[case])
        require(D(account["control"]) == original["cash"], "daily control")
        require(list(before) == list(after), "month boundaries")
        snapshots = [lib["paired"](dict(identity, month=m), before[m], after[m]) for m in before]
        total = lib["paired"](identity, original, new)
        require(sum(m["delta_net"] for m in snapshots) == total["delta_net"], "sum across months")
        monthly.extend(snapshots)
        totals.append(total)
        if window == "restart":
            prior = ("full", feed, micro)
            rows, events = overlap(feed, micro, reviews[prior], reviews[case], sales[prior], sales[case])
            shared.extend(rows)
            differences.extend(events)
    require((len(monthly), len(totals), len(shared)) == (80, 8, 8), "case counts")
    outputs = [("Monthly.csv", monthly), ("Totals.csv", totals), ("Overlap.csv", shared),
               ("Differences.csv", differences)]
    require(all(not (OUT / name).exists() for name, _ in outputs), "preserve first report")
    for name, data in outputs:
        with (OUT / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(data[0]) if data else DIFF_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
        print(name, len(data), hashlib.sha256((OUT / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agreement", required=True)
    parser.add_argument("--choices", required=True)
    parser.add_argument("--path", default="breadth/Choices.csv")
    args = parser.parse_args()
    with localcontext() as ctx:
        ctx.prec = 80
        report(args.agreement, args.choices, args.path)
