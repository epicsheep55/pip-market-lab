"""A second arithmetic path, using cents and integer fractions. No simulation import."""
from fractions import Fraction as F
from pathlib import Path
from collections import defaultdict
from hashlib import sha256
import csv
import json

root = Path(__file__).resolve().parent
def pennies(x):
    y = 100 * F(str(x))
    assert y.denominator == 1, y
    return int(y)
def round_pos(n):
    return int(n + F(1,2))
with (root/"Monthly.csv").open(encoding="utf-8",newline="") as source:
    groups = defaultdict(list)
    for r in csv.DictReader(source):
        groups[r["asset"]+"/"+r["scenario"]].append(r)
result = json.loads((root/"Summary.json").read_text(encoding="utf-8"))
for path,h in result["sha256"].items():
    assert sha256((root/path).read_bytes()).hexdigest() == h
assert set(groups)==set(result["scenarios"])
row_count, checkpoint_count = 0,0
for k,rows in groups.items():
    photo = k.startswith("photo/")
    price = 3750000 if photo else 3960000
    cash = 4000000 - price
    total = 0
    summary = result["scenarios"][k]
    for m, r in enumerate(rows,1):
        row_count+=1
        assert int(r["m"]) == m
        net = pennies(r["net_flow"])
        assert net == pennies(r["modeled_receipt_before_charges"])-pennies(r["admin"])-pennies(r["modeled_friction"])
        total += net
        cash += net
        assert cash == pennies(r["cash"])
        if str(m) in summary["checkpoints"]:
            checkpoint_count+=1
            check = summary["checkpoints"][str(m)]
            assert total == pennies(check["net_receipts"])
            assert cash == pennies(check["cash_excluding_unpriced_rights"])
            assert cash-4000000 == pennies(check["no_exit_proceeds_net_vs_cash"])
            if m in [12,16]:
                assert 4000000 + 400000*m - cash == pennies(check["required_net_exit_for_goal"])
    assert summary["terminal_month"]==len(rows)
    if k=="photo/base":
        assert [int(r["m"]) for r in rows if pennies(r["net_flow"])>0]==[2,5,8,11,14]
        assert total == round_pos(F(971900*98*5,400))-19800
    if k=="photo/without_license":
        assert sum(pennies(r["net_flow"]) for r in rows[:12]) == (9719-8000)*98 - 9900
    if k=="trademark_waiver/base":
        assert total == round_pos(F(4642*86*98,10))
        assert len([r for r in rows if pennies(r["net_flow"])>0]) == 35
    if k=="trademark_waiver/annual_decay":
        assert total == round_pos(4642*98*(sum(F(3,4)**i for i in range(8))+F(3,5)*F(3,4)**8))
assert result["photo"]["shortfall_even_with_buyback"] == 48000-37500-9719
assert result["trademark"]["standard_excess"] == 39600+500-40000
assert row_count == result["monthly_rows"] == 982
report = dict(status="PASS",scope="Arithmetic only, same author. No independent verification of market evidence or paperwork.",scenarios=len(groups),rows=row_count,checkpoints=checkpoint_count,summary_sha256=sha256((root/"Summary.json").read_bytes()).hexdigest(), checker_sha256=sha256((root/"check.py").read_bytes()).hexdigest())
(root/"Checks.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
print(report)
