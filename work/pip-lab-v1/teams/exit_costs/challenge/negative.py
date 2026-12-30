"""Deliberately change copies of the published fixtures. Never modify the input."""
from copy import deepcopy
from fractions import Fraction as F
import json
from math import ceil
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
audit = run_path(str(HERE / "verify.py"))
grid = json.loads((HERE.parent / "grid.json").read_bytes())
paths = json.loads((HERE.parent / "paths.json").read_bytes())
need = audit["need"]
cases, _, _ = audit["grid"](grid)
audit["paths"](paths, cases)
key = "standard-165-620000-asset_then_bridge"
rejected = []


def reject(field, fn):
    try:
        fn()
    except ValueError as e:
        need(e.args[0][0][0] == field, ("unexpected rejection", e.args))
        rejected.append(field)
    else:
        raise ValueError(("invalid input passed", field))


for field in ("opening", "inverse", "refusal"):
    altered = deepcopy(grid)
    row = next(r for r in altered if r["id"] == key)
    if field == "opening":
        row["reverse"] -= 1
    if field == "inverse":
        row["break_even"]["held"]["price"] += 1
    if field == "refusal":
        row["failures"] = ["strict85"]
    reject(field, lambda: audit["grid"](altered))

for field, path in (("arm","absent_quote"),("no_credit","failed_sale"),
                    ("partial_basis","absent_mark"),("sale_sequence","rally_gap")):
    altered = deepcopy(paths)
    arm = next(r for r in altered if r["id"] == key and r["path"] == path)["staged"]
    if field == "arm":
        arm["net"] = arm["spend_delta"]
    if field == "no_credit":
        arm["events"][-1]["proceeds_micro"] = 0
    if field == "partial_basis":
        arm["realized_n"] += 1
    if field == "sale_sequence":
        arm["events"][0]["sold_raw"] += 1
    reject(field, lambda: audit["paths"](altered,cases))

# Marginal values deliberately straddle each public source rule.
impact = [bp for bp in (99,100,101) if F(bp,10000) <= F("0.01")]
native = [u for u in (1149999,1150000,1150001) if u - 1000000 >= 3 * 50000]
received = [u for u in (595128,595129) if u - 100000 * F("0.06129") >= 620000 * F(".95")]
screening = ceil(F(50000)*F("0.06129")/100)*100
need(impact == [99,100] and native == [1150000,1150001] and received == [595129]
     and screening == 3100, "boundary check")
print(json.dumps(dict(rejected_edits=rejected, impact_bps_accepted=impact,
                      native_remaining_accepted=native, reverse_accepted=received,
                      fee_screen_micro=screening),indent=2))
