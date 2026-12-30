"""Generate synthetic paired review material. No timing inferred."""
import ast
import hashlib
import json
from itertools import accumulate
from pathlib import Path
from copy import deepcopy
import sys

ROOT = Path(__file__).resolve().parent
LIB = ROOT.parent / "license"
sys.path.insert(0, str(LIB))
from check import reconcile

def hashfile(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write(name, value):
    data = json.dumps(value, indent=2) + "\n"
    p = ROOT / name
    if p.exists():
        assert p.read_text(encoding="utf-8") == data
    else:
        p.write_text(data, encoding="utf-8")

source = LIB / "challenge" / "checklist.py"
tree = ast.parse(source.read_text(encoding="utf-8"))
only = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "checklist"]
assert len(only) == 1
scope = dict(accumulate=accumulate)
exec(compile(ast.Module(body=only, type_ignores=[]), str(source), "exec"), scope)
checklist = scope["checklist"]
classes = ("balanced", "valid zero", "missing fee", "late source", "quantity", "open",
           "loser removed", "headline", "duplicated", "altered declaration")
cases, keys = [], []
for i in range(20):
    for f in ("X", "Y"):
        num = 10 * i + (1 if f == "X" else 7)
        length = 3 if i < 10 else 5
        # The last position is always a loss. No credit for a missing sale.
        sample = []
        for j in range(length):
            t = 6 * j + 1
            price = 105 + (num + 11 * j) % 38
            sample.append(dict(id=f"R{num}-{j}", known=t, decided=t+1, bought=t+2,
                               settled=t+4, status="settled", qty=2, sold=2, entry_unit=price,
                               exit_unit=price+(12 if j < length-1 else -9),
                               entry_fee=2+num%3, exit_fee=1+j%2))
        original = [r["id"] for r in sample]
        given = deepcopy(original)
        category = i % 10
        if category == 1:
            sample[-1]["exit_unit"] = 0
        if category in (6, 9):
            sample.pop()
            if category == 9:
                given.pop()
        if category == 8:
            sample.append(deepcopy(sample[-1]))
        declared = sum((x["exit_unit"]-x["entry_unit"])*2-x["entry_fee"]-x["exit_fee"] for x in sample)
        if category == 2:
            sample[-1]["entry_fee"] = None
        if category == 3:
            sample[-1]["known"] = sample[-1]["decided"] + 1
        if category == 4:
            sample[-1]["sold"] = 1
        if category == 5:
            sample[-1]["status"] = "open"
        if category == 7:
            declared += 1
        case = dict(pair=f"P{i+1:02d}", file=f, manifest=given, sample=sample, claim_cents=declared)
        cases.append(case)
        key = dict(pair=case["pair"], file=f, category=classes[category],
                   expected_pass=category < 2, original=original)
        for stage, manifest in (("provided", given), ("independent", original)):
            product = reconcile(manifest, sample, declared)["reason"] is None
            manual = checklist(dict(case, manifest=manifest))
            assert product == manual
            assert product == (category < 2 or (stage == "provided" and category == 9))
            key[stage] = {"tool":product, "checklist":manual, "false_clear":product and category >= 2}
        keys.append(key)

write("Reports.json", cases)
write("Key.json", keys)
write("Originals.json", [{k:v for k,v in key.items() if k in ("pair","file","original")} for key in keys])
summary = dict(synthetic_reports=len(cases), matched_pairs=len(cases)//2, paired_methods_agree=len(keys),
               legitimate=sum(k["expected_pass"] for k in keys), defects=sum(not k["expected_pass"] for k in keys),
               false_clear_provided=sum(k["provided"]["false_clear"] for k in keys),
               false_clear_independent=sum(k["independent"]["false_clear"] for k in keys),
               timed_human_reports=0, paying_customers=0,
               hashes={str(p.relative_to(ROOT.parent)):hashfile(p) for p in
                       (ROOT / "PairsPlan.md", Path(__file__), source, LIB / "check.py", ROOT / "Reports.json",
                        ROOT / "Key.json", ROOT / "Originals.json")})
write("PairResults.json", summary)
print(json.dumps(summary))
