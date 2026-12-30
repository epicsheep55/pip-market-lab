"""Verify numerical agreement with Jev Pulse's independent paper-data check."""
from decimal import Decimal as D
from pathlib import Path
import subprocess
import json
import sys
import hashlib
import csv

ROOT = Path(__file__).resolve().parent


def load(name):
    return json.loads((ROOT / name).read_bytes())


ours = load("Results.json")
assert json.loads(subprocess.check_output([sys.executable, "-B", "-I", "-S", str(ROOT / "check.py")])) == ours
theirs = load("critic/Counts.json")
fills = load("critic/Fills.json")
comparisons = 0


def same(a,b):
    global comparisons
    assert D(a) == D(b), (a,b)
    comparisons += 1


def group(a,b):
    for x,y in {
        "round_trips":"trips", "wins":"wins", "gross":"gross",
        "net_fees":"net_fees", "signed_funding_subtracted":"funding_expense",
        "after_rebate":"net", "no_rebate":"net_list", "without_best":"net_without_best",
    }.items():
        same(a[x], b[y])


for name, their_name in (("first38","2026-10-05-final"),("later137","2026-10-06-pre-fix")):
    a,b = ours[name],theirs[their_name]
    for subset in ("all","crypto","crypto_short","crypto_long","metals"):
        group(a[subset], b[subset])
    for subset in ("long","short"):
        group(a[subset], b["all_"+subset])
    for symbol,other in b["by_symbol"].items():
        group(a[symbol], other)
group(ours["first31"]["all"],theirs["2026-10-05-final"]["first_31"])
for a,b in (("October_5_1325_UTC","through_1325_UTC"),("October_5_134919_UTC","through_export")):
    for x,y in (("fills","fills"),("open","opens"),("open_fees","unclosed_fees"),
                ("total_fees","total_fees"),("realized_after_all_entry_fees","cash_change_after_reported_closed_funding")):
        same(ours[a][x],fills[b][y])
for x,y in (("marked_change_reported","mark_gain_per_export"),("implied_unrealized","unclosed_mark_inferred"),
            ("marked_without_rebate_same_marks","change_list_fees_unchanged_fills")):
    same(ours["October_5_134919_UTC"][x],fills[y])
with (ROOT/"Oct05.csv").open(encoding="ascii") as f:
    sol = [r for r in csv.DictReader(f) if r["symbol"] == "SOLUSDT"]
    assert len(sol)==7 and all(r["side"]=="short" and D(r["pnl"])>0 for r in sol)
print(json.dumps({"matched_scalar_values":comparisons,"first_closed_SOL_shorts":len(sol),
                  "files":{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest()
                           for p in ("Results.json","critic/Counts.json","critic/Fills.json")}},indent=2))
