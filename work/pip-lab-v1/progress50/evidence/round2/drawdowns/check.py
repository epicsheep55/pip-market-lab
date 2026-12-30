"""Python 3.12 -B check.py > Drawdowns.csv. Read only the two archived ledgers."""
import csv, sys
from decimal import Decimal as D
from itertools import product
from pathlib import Path

if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
    raise RuntimeError("Use Python 3.12 -B without optimization")
base = Path(__file__).resolve().parents[3]
keys = list(product(("original", "robustness/omit_jump", "costs/impulse"), ("all", "recent"), ("0", "200")))

def groups(path):
    result = {k: [] for k in keys}
    with path.open(encoding="ascii", newline="") as f:
        for r in csv.DictReader(f, strict=True):
            k = r["rule"], r["span"], r["micro"]
            if k in result:
                result[k].append(r)
    return result

sales = groups(base / "Sales.csv")
months = groups(base / "evidence/calculator/AccountsMonthly.csv")
output = []
for key in keys:
    ledger, monthly = sales[key], months[key]
    start = "2025-08" if key[1] == "all" else "2026-08"
    labels = [r["month"] for r in monthly]
    assert labels == [f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13) if f"{y}-{m:02d}" >= start]
    dates, balances = [start + "-01T00:00Z"], [D(8)]
    for r in ledger:
        assert dates[-1] < r["exit"] and r["exit"][:7] in labels
        assert D(r["net"]) == D(r["credit"]) - D(r["debit"])
        assert D(r["settled"]) == balances[-1] + D(r["net"])
        dates.append(r["exit"])
        balances.append(D(r["settled"]))
    n = 0
    for m in monthly:
        assert m["account_resolved"] == "1"
        earlier = n
        n += int(m["sales"])
        assert all(d[:7] == m["month"] for d in dates[earlier+1:n+1])
        assert balances[n] - balances[earlier] == D(m["closed_net"])
        assert balances[n] == D(m["start_plus_closed_net"]) == D(m["cash"]) + D(m["open_debit"])
    assert n == len(ledger) and D(monthly[-1]["open_debit"]) == 0
    peak, loss = 0, D(0)
    for j, value in enumerate(balances):
        if value > balances[peak]:
            peak = j
        if balances[peak] - value > loss:
            high, low, loss = peak, j, balances[peak] - value
    assert loss > 0
    assert loss == max(balances[i]-balances[j] for i in range(n) for j in range(i+1, n+1))
    recovery = next((dates[j] for j in range(low+1, n+1) if balances[j] >= balances[high]), "unrecovered")
    output.append((*key, n, dates[high], balances[high], dates[low], balances[low], loss,
                   f"{100*loss/balances[high]:.6f}", recovery, balances[-1],
                   max(D(0), balances[high]-balances[-1]), max(balances)-balances[-1]))
w = csv.writer(sys.stdout, lineterminator="\n")
w.writerow("rule span micro sales peak_utc peak trough_utc trough loss loss_pct recovery_utc end end_gap_to_episode_peak end_gap_to_highest".split())
w.writerows(output)
print(len(output), "paths,", sum(map(len, sales.values())), "sales,", sum(map(len, months.values())), "monthly reconciliations", file=sys.stderr)
