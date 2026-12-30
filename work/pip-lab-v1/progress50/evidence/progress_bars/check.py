"""Recompute both historical setback shares from two existing public ledgers."""
import csv
import json
import sys
from decimal import Decimal as D, getcontext
from pathlib import Path

if not __debug__ or sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode:
    raise SystemExit("Use Python 3.12 -B without optimization")
getcontext().prec = 50
lab = Path(__file__).resolve().parents[3]
brief = lab / "runs/brief29"
page = (brief / "Readiness.md").read_text(encoding="utf-8")
summary = json.loads((brief / "margin/Summary.json").read_bytes())["costs"]
charged = json.loads((brief / "margin/Lots.json").read_bytes())["200"]["active"]
with (lab / "teams/quantity_hold/Sales.csv").open(encoding="ascii", newline="") as f:
    original = [r for r in csv.DictReader(f) if r["case"] == "all/10/lot"]

start = D(8)
net = [D(r["credit"]) - D(r["debit"]) for r in original]
gain = sum(net)
base = start + gain
best = max(net)
assert len(original) == len(charged) == 266
assert base == D(original[-1]["settled"]) == D(summary["0"]["cash"])
assert best == D(summary["0"]["best"]) and base - best == D(summary["0"]["less_best"])

fee = D("0.0002")
cash, resized = start, 0
for r, t in zip(original, charged, strict=True):
    assert t[:5] == [r[k] for k in ("decision_utc", "symbol", "entry_utc", "exit_utc", "reason")]
    units, buy, sell, debit, credit, profit, settled = map(D, t[5:])
    assert (buy, sell) == (D(r["buy"]), D(r["sale"]))
    assert debit == units * buy * D("1.001") + fee
    assert credit == units * sell * D("0.999") - fee
    cash += credit - debit
    assert profit == credit - debit and cash == settled
    resized += units != D(r["units"])
paid = 2 * fee * len(charged)
assert resized == summary["200"]["changed"] == 95
assert cash == D(summary["200"]["cash"]) and paid == D(summary["200"]["extra_paid"])
assert base - cash != paid

assert f"{100*gain:.2f}¢ profit" in page
for name, end in (("Extra $0.0002", cash), ("Remove the largest winner", base - best)):
    setback, gap = base - end, start - end
    assert setback == gain + gap and gap > 0
    pct = 100 * gain / setback
    blocks = round(pct / 5)
    bar = "█" * blocks + "░" * (20 - blocks)
    row, = (line for line in page.splitlines() if line.startswith("| " + name))
    assert f"`{bar}` {pct:.1f}% | {100*gap:.2f}¢ |" in row
    assert f"{100*setback:.2f}¢" in page
    print(f"{name}: {gain}/{setback} = {pct:.6f}%, gap ${gap}, {blocks}/20 blocks")
print(f"2/2 bars verified. Gross fee denominator would give {gain*100/paid:.1f}%.")
