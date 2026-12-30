"""Optional read-only reconciliation after independent reconstruction."""
from pathlib import Path
from csv import DictReader
import json
import sys
assert sys.version_info[:2] == (3,12) and __debug__
here = Path(__file__).resolve().parent
result = json.loads((here/"Check.json").read_text(encoding="ascii"))
def rows(name, count):
    with (here.parent/name).open(encoding="utf-8-sig",newline="") as f:
        rows = list(DictReader(f))
    assert len(rows)==count
    return rows
def account(row):
    return result["accounts"][row["cost"]][row["method"]]
comparisons = []
for r in rows("Months.csv",36):
    for k in ("ending","gain","paid_cash"):
        comparisons.append((k,account(r)["months"][r["session"]][k],r[k]))
    comparisons.append(("index",result["index"][r["cost"]][r["session"]],r["index_ending"]))
for r in rows("Delays.csv",12):
    comparisons.append(("delayed",account(r)["delay"][r["start"]],r["article"]))
for r in rows("Positions.csv",18):
    comparisons.append(("profit",account(r)["per_name_profit"][r["ticker"]],r["profit"]))
for r in rows("Omissions.csv",54):
    if r["start"]=="2025-12-31":
        comparisons.append(("omit one",account(r)["leave_each_third_idle"][r["ticker"]],r["leave_named_third_idle"]))
        comparisons.append(("omit two",account(r)["leave_other_two_idle"][r["ticker"]],r["leave_other_two_idle"]))
for field,expected,actual in comparisons:
    assert actual==expected,(field,expected,actual)
assert len(comparisons)==210
print("Matched",len(comparisons),"reported dollar fields, including repeated controls.")
