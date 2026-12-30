"""PIP-377. Attribute released daily and single-extension turnover by matched account."""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path


OUT = Path(__file__).resolve().parent
NEW = OUT.parent
OLD = OUT.parents[2] / "source"
OLD_HASH = "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9"
CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
H = timedelta(hours=1)
GRID = 6 * H
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
ZERO = D(0)


def require(condition, description):
    if not condition:
        raise ValueError(description)


def utc(text):
    t = datetime.fromisoformat(text)
    require(t.utcoffset() == timedelta(0) and not (t.minute or t.second or t.microsecond), "UTC hours")
    return t


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def first_clock(exit_time):
    """Sale-hour reviews are blocked, including a stop exactly on a six-hour grid line."""
    return exit_time + (6 - exit_time.hour % 6) * H


def checked_files(folder, name, expected):
    blob = (folder / name).read_bytes()
    require(hashlib.sha256(blob).hexdigest() == expected, name)
    hashes = json.loads(blob)["files"]
    for table in (("Accounts.csv", "Sales.csv", "Renewals.csv") if folder == NEW
                  else ("Accounts.csv", "Sales.csv")):
        with (folder / table).open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == hashes[table], table)


def data(folder, name):
    result = {case: [] for case in CASES}
    with (folder / name).open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if folder == OLD:
                if r["mode"] != "daily" or r["execution"] != r["signal"]:
                    continue
                feed = r["execution"]
            else:
                feed = r["feed"]
            result[r["window"], feed, r["micro"]].append(r)
    return result


def join(sales, renewals):
    rows = {(r["decision"], r["symbol"]): r for r in renewals}
    require(len(rows) == len(sales) == len(renewals), "renewal coverage")
    result = []
    for lot in sales:
        decision, name = lot["decision"], lot["symbol"]
        r = rows.pop((decision, name))
        review = utc(decision) + 24*H
        status = r["status"]
        require(utc(r["review"]) == review, "renewal time")
        require(status in {"stopped", "late", "different", "close", "open", "extended"}, "renewal status")
        require((status == "stopped") == (utc(lot["exit"]) < review), "premature stop")
        if status == "extended":
            require(r["fresh"] == name, "wrong renewal coin")
        result.append(dict(lot, extended=int(status == "extended")))
    require(not rows, "unmatched renewal")
    return result


def summarize(case, account, sales, allow_extensions):
    window, feed, micro = case
    start = datetime({"full": 2025, "restart": 2026}[window], 8, 1, tzinfo=timezone.utc)
    total_hours = (END - start) // H
    require(int(account["missing"]) == int(account["unresolved"]) == 0, "incomplete outcomes")
    require(not account.get("problem") and D(account.get("outstanding_debit", "0")) == 0, "open debit")
    require(len(sales) == int(account["sales"]), "sales count")
    metrics = dict(sales=len(sales), stops=0, assessments=0, extensions=0,
                   overridden_at_review=0, deferred=0, stop_in_first_extra_hour=0,
                   extended_to_expiry=0, transitions=max(0, len(sales)-1),
                   same_name=0, first_clock=0, same_first=0, same_later=0, different_first=0,
                   hours_available=total_hours, hours_low=0, hours_high=0, principal=ZERO,
                   debit=ZERO, credit=ZERO, gross=ZERO, costs=ZERO, net=ZERO, fixed=ZERO)
    history = []
    settled = D(8)
    fee = D(micro) / 1_000_000
    for r in sales:
        d, entry, sale = (utc(r[k]) for k in ("decision", "entry", "exit"))
        require((d-start) % GRID == timedelta(0) and start <= d and d + 25*H < END, "review horizon")
        require(entry == d + H and entry <= sale < END, "entry and sale times")
        extended = int(r["extended"])
        require(extended in (0, 1) and (allow_extensions or not extended), "extension count")
        scheduled = d + (49 if extended else 25) * H
        require(scheduled < END, "extension crosses horizon")
        if extended:
            require(sale >= d + 24*H, "extension before review")
        stop = r["reason"] == "stop"
        require((stop and sale < scheduled) or (r["reason"] == "time" and sale == scheduled),
                "exit chronology")
        duration = (sale - entry) // H
        metrics["hours_low"] += duration
        metrics["hours_high"] += duration + int(stop)
        metrics["stops"] += int(stop)
        metrics["extensions"] += extended
        metrics["assessments"] += int(allow_extensions and sale >= d + 24*H)
        metrics["overridden_at_review"] += int(extended and sale == d + 24*H)
        metrics["deferred"] += int(extended and sale >= d + 25*H)
        metrics["stop_in_first_extra_hour"] += int(extended and sale == d + 25*H)
        metrics["extended_to_expiry"] += int(extended and not stop)
        principal = D(r["buy"]) * D(r["units"])
        debit, credit, net, gross = (D(r[k]) for k in ("debit", "credit", "net", "gross"))
        require(principal * D("1.001") + fee == debit, "buy fee")
        require(D(r["sell"]) * D(r["units"]) * D(".999") - fee == credit, "sale fee")
        require(D(".42") <= principal < debit <= D(".62") and credit - debit == net, "recorded terms")
        require(gross >= net, "negative cost")
        settled += net
        require(settled == D(r["settled"]), "recorded cash")
        metrics["principal"] += principal
        metrics["debit"] += debit
        metrics["credit"] += credit
        metrics["gross"] += gross
        metrics["net"] += net
        metrics["costs"] += gross - net
        metrics["fixed"] += 2 * fee
        if history:
            prev = history[-1]
            next_slot = first_clock(prev["exit"])
            require(d >= next_slot, "overlapping purchase")
            first = d == next_slot
            same = r["symbol"] == prev["symbol"]
            metrics["same_name"] += int(same)
            metrics["first_clock"] += int(first)
            metrics["same_first"] += int(same and first)
            metrics["same_later"] += int(same and not first)
            metrics["different_first"] += int(not same and first)
            prev.update(next_time=d, next_name=r["symbol"], next_first=first, next_same=same)
        history.append(dict(decision=d, symbol=r["symbol"], entry=entry, exit=sale,
                            extended=extended, units=D(r["units"]), debit=debit, stop=stop,
                            next_time=None, next_name="", next_first=False, next_same=False))
    require(metrics["same_name"] == metrics["same_first"] + metrics["same_later"], "same count")
    require(metrics["extensions"] == metrics["deferred"] + metrics["overridden_at_review"], "deferrals")
    require(metrics["first_clock"] == metrics["same_first"] + metrics["different_first"], "first count")
    require(metrics["hours_high"] <= total_hours, "exposure upper bound")
    require(settled == D(account["cash"]) == 8 + metrics["net"] == 8 + metrics["credit"] - metrics["debit"],
            "final settlement")
    require(metrics["gross"] == D(account["gross"]) and metrics["costs"] == D(account["cost"]), "cost bridge")
    require(metrics["stops"] == int(account["stops"]), "stops")
    if "extensions" in account:
        require(metrics["extensions"] == int(account["extensions"]), "extension total")
    return metrics, history


def matched(identity, old, new):
    """Follow the next actual daily purchase for each matching extended lot."""
    baseline = {(r["decision"], r["symbol"], r["units"], r["debit"]): r for r in old}
    rows = []
    for t in new:
        if not t["extended"]:
            continue
        prev = baseline.get((t["decision"], t["symbol"], t["units"], t["debit"]))
        same = bool(prev and prev["next_same"])
        first = bool(prev and prev["next_first"])
        blocked = bool(prev and prev["next_time"] and prev["next_time"] <= t["exit"])
        rows.append(dict(identity, decision=iso(t["decision"]), symbol=t["symbol"],
                         extended_exit=iso(t["exit"]), deferred=int(t["exit"] >= t["decision"] + 25 * H),
                         original_match=int(prev is not None),
                         original_exit=iso(prev["exit"]) if prev else "",
                         next_original_decision=iso(prev["next_time"]) if prev and prev["next_time"] else "",
                         next_original_symbol=prev["next_name"] if prev else "",
                         same_next=int(same), first_clock=int(first), same_first=int(same and first),
                         still_held=int(blocked), same_still_held=int(same and blocked),
                         same_first_still_held=int(same and first and blocked)))
    return rows


def report(agreement):
    checked_files(OLD, "Receipt.json", OLD_HASH)
    checked_files(NEW, "Agreement.json", agreement)
    old_accounts, new_accounts = (data(d, "Accounts.csv") for d in (OLD, NEW))
    old_sales, new_sales = (data(d, "Sales.csv") for d in (OLD, NEW))
    renewals = data(NEW, "Renewals.csv")
    pairs, extensions = [], []
    for case in CASES:
        tag = dict(zip(("window", "feed", "micro"), case))
        before, = old_accounts[case]
        after, = new_accounts[case]
        require(D(before["cash"]) == D(after["control"]), "daily comparison")
        a, baseline = summarize(case, before, old_sales[case], False)
        b, trial = summarize(case, after, join(new_sales[case], renewals[case]), True)
        row = dict(tag)
        for key in a:
            row["old_" + key] = a[key]
            row["new_" + key] = b[key]
        row["principal_reduction"] = a["principal"] - b["principal"]
        row["debit_reduction"] = a["debit"] - b["debit"]
        row["cost_saving"] = a["costs"] - b["costs"]
        row["fixed_saving"] = a["fixed"] - b["fixed"]
        row["gross_change"] = b["gross"] - a["gross"]
        row["net_change"] = b["net"] - a["net"]
        require(row["gross_change"] + row["cost_saving"] == row["net_change"], "saving bridge")
        evidence = matched(tag, baseline, trial)
        require(len(evidence) == b["extensions"], "commitment count")
        for field in ("original_match", "same_next", "first_clock", "same_first",
                      "still_held", "same_still_held", "same_first_still_held"):
            row["extended_" + field] = sum(q[field] for q in evidence)
        pairs.append(row)
        extensions.extend(evidence)
    require(len(pairs) == 8, "case count")
    files = [("Turnover.csv", pairs), ("Extensions.csv", extensions)]
    require(all(not (OUT / name).exists() for name, _ in files), "retain existing output")
    for name, entries in files:
        fields = list(entries[0]) if entries else (
            "window feed micro decision symbol extended_exit deferred original_match original_exit "
            "next_original_decision next_original_symbol same_next first_clock same_first "
            "still_held same_still_held same_first_still_held").split()
        with (OUT / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(entries)
        print(name, len(entries), hashlib.sha256((OUT / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agreement", required=True)
    args = parser.parse_args()
    with localcontext() as ctx:
        ctx.prec = 80
        report(args.agreement)
