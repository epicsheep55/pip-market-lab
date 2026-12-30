"""Recalculate the known examples via the free checklist, separate from the proposed product."""
import json
from itertools import accumulate
from pathlib import Path

work = Path(__file__).resolve().parent
examples = json.loads((work.parent / "Cases.json").read_text(encoding="utf-8"))


def checklist(case):
    sheet = case["sample"]
    ids = [x["id"] for x in sheet]
    if ids != case["manifest"] or len(ids) != len(set(ids)):
        return False
    events = [t for x in sheet for t in (x["decided"], x["bought"], x["settled"])]
    if events != sorted(set(events)) or any(x["known"] > x["decided"] for x in sheet):
        return False
    entries = []
    for x in sheet:
        if x["status"] != "settled" or not x["qty"] == x["sold"] > 0:
            return False
        if any(x[z] is None for z in ("entry_unit", "exit_unit", "entry_fee", "exit_fee")):
            return False
        entries.extend([-x["entry_unit"] * x["qty"] - x["entry_fee"],
                        x["exit_unit"] * x["sold"] - x["exit_fee"]])
    return min(accumulate(entries, initial=800)) >= 0 and sum(entries) == case["claim_cents"]


results = []
for case in examples:
    baseline = checklist(case)
    product = case["receipt"]["status"] == "arithmetic agrees only"
    results.append(dict(example=case["example"], group=case["group"], checklist_agrees=baseline,
                        library_agrees=product, difference=baseline != product))
print("Compared", len(results), "disagreements", sum(r["difference"] for r in results))
print("Blind spot passes", sum(r["checklist_agrees"] for r in results if r["group"]=="blind spot"))
(work / "Results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
