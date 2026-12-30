"""Compare existing after-cost monthly settlements on matching calendars."""
import csv
import sys
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3, 12)
root = Path(__file__).resolve().parents[3]
rules = ("original", "robustness/omit_jump", "costs/impulse")
levels = ("0", "200")
boundary = "2026-08"
months = [f"{y}-{m:02}" for y in (2025, 2026) for m in range(1, 13) if y == 2026 or m >= 8]


def read(file, fields):
    groups = defaultdict(list)
    with (root / file).open(encoding="utf-8-sig", newline="") as data:
        for r in csv.DictReader(data):
            if r["rule"] in rules and r["micro"] in levels and r["span"] in {"all", "recent"}:
                groups[r["rule"], r["span"], r["micro"]].append(tuple(r[k] for k in fields))
    assert len(groups) == 12
    return groups


sales = read("Sales.csv", ["entry", "exit", "net"])
reported = read("evidence/calculator/AccountsMonthly.csv",
                ["month", "sales", "closed_net", "partial", "account_resolved"])
monthly = {}
for key, ledger in sales.items():
    assert ledger == sorted(ledger)
    assert all(left[1] < right[0] for left, right in zip(ledger, ledger[1:]))
    calendar = months if key[1] == "all" else months[12:]
    assert [r[0] for r in reported[key]] == calendar
    assert all(calendar[0] <= entry[:7] <= exit_[:7] <= calendar[-1] for entry, exit_, _ in ledger)
    monthly[key] = {}
    for month, count, net, partial, resolved in reported[key]:
        closed = [D(n) for e, x, n in ledger if x[:7] == month]
        assert len(closed) == int(count) and sum(closed, D(0)) == D(net)
        assert bool(int(partial)) == (month == "2026-12") and resolved == "1"
        monthly[key][month] = D(net)

print("Checked monthly rows", sum(map(len, reported.values())), "sale records", sum(map(len, sales.values())))
for level in levels:
    for rule in rules:
        all_sales = sales[rule, "all", level]
        restart = sales[rule, "recent", level]
        carried = [e for e, x, n in all_sales if e[:7] < boundary <= x[:7]]
        later = [e for e, x, n in all_sales if e[:7] >= boundary]
        print(level, rule, "last 100 sales", all_sales[-100][1], all_sales[-1][1],
              sum(D(n) for e, x, n in all_sales[-100:]), "carried", carried,
              "later entries", len(later), "restart entries", len(restart),
              "restart dates shared", len(set(later) & {e for e, x, n in restart}))
        for span, interval in [("all", months), ("all", months[:12]), ("all", months[12:]),
                                ("recent", months[12:])]:
            pairs = [(monthly[rule, span, level][m], monthly["original", span, level][m]) for m in interval]
            print(span, len(interval), "net", sum(a for a, b in pairs), "vs original", sum(a-b for a,b in pairs),
                  "ahead", sum(a>b for a,b in pairs), "gains", sum(a>0 for a,b in pairs),
                  "both", sum(a>b and a>0 for a,b in pairs))
            if span == "recent":
                print("Aug-Nov", sum(a for a,b in pairs[:-1]), "December to 27th", pairs[-1][0],
                      "favorable months", [m for m, (a,b) in zip(interval, pairs) if a>0])
