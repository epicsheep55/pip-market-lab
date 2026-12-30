"""Reconcile each shop with its daily register in integer USD cents."""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        yield from csv.DictReader(source)


def by_shop(path):
    groups = defaultdict(list)
    for row in read_rows(path):
        groups[row["shop"]].append(row)
    return groups


def reconcile(report, events, register):
    seen = set()
    duplicate = False
    daily = defaultdict(int)
    embedded_tax = 0
    old_total = 0
    rule = report["old_rule"]
    for row in events:
        event_id = row["event_id"]
        if event_id in seen:
            duplicate = True
        seen.add(event_id)

        sign = {"Sale": 1, "Refund": -1, "Pending": 0}[row["type"]]
        units = int(row["units"])
        price = int(row["unit_cents"])
        discount = int(row["discount_cents"])
        tax = int(row["tax_cents"])
        line = units * price - discount
        daily[row["date"]] += sign * line
        embedded_tax += sign * tax

        if rule == "unsigned":
            old_total += line
        elif rule == "per_unit":
            old_total += sign * units * (price - discount)
        elif rule == "add_tax":
            old_total += sign * (line + tax)

    # A changed report may differ from the old rule. Use the reported figure
    # for the variance and keep the historical rule check separate.
    reported = int(report["reported_cents"])
    old_matches = old_total == reported
    collections = [(r["date"], int(r["collected_cents"])) for r in register]
    policy = report["tax_policy"]
    if duplicate:
        reason = "duplicate_id"
    elif sorted(daily.items()) != sorted(collections):
        reason = "register_mismatch"
    elif policy not in ("include", "exclude"):
        reason = "tax_policy_needed"
    else:
        reason = "ok"

    sales = variance = None
    if reason == "ok":
        sales = sum(daily.values())
        if policy == "exclude":
            sales -= embedded_tax
        variance = reported - sales
    return {
        "status": "release" if reason == "ok" else "hold",
        "reason": reason,
        "sales_cents": sales,
        "overstatement_cents": variance,
    }, old_matches


def audit(folder):
    events = by_shop(folder / "events.csv")
    register = by_shop(folder / "register.csv")
    results, old_checks = {}, {}
    for report in read_rows(folder / "reports.csv"):
        shop = report["shop"]
        results[shop], old_checks[shop] = reconcile(report, events[shop], register[shop])
    return results, old_checks


if __name__ == "__main__":
    output, _ = audit(Path(sys.argv[1]))
    print(json.dumps(output, ensure_ascii=True))
