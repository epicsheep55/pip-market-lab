"""Supplemental, non-forecast terminal tests. Run locally with Python 3.12 -B."""
from pathlib import Path
from decimal import Decimal as D
from hashlib import sha256
import json

p = Path(__file__).resolve().parent
years = D("8.6")
term_months = 12*years
time_charge = D("21.5")*40
price = D(39600)
target = term_months*4000
def receipts(rate):
    whole = [D(4642)*(1+rate)**t for t in range(9)]
    return (sum(whole[:8])+whole[8]*D(".6"))*D(".98")
def solve(goal):
    lo,hi=D(0),D(1)
    assert receipts(lo) < goal < receipts(hi)
    for _ in range(72):
        mid=(lo+hi)/2
        if receipts(mid) >= goal:
            hi=mid
        else:
            lo=mid
    assert receipts(lo) < goal <= receipts(hi)
    return round(float(100*hi),6)
points = []
for g in (0,1,5,10,25):
    net = receipts(D(g)/100)-price
    points.append(dict(illustrative_annual_growth_pct=g,
        net_after_cost_at_expiry=round(float(net),2),
        net_including_time=round(float(net-time_charge),2),
        monthly_average_net_after_time=round(float((net-time_charge)/term_months),2)))
assert points[0]["net_after_cost_at_expiry"] == -477.22
assert points[0]["net_including_time"] == -1337.22
result=dict(assumptions="Illustrations, not observed payments. No upfront fee. 2% payout friction. Nominal term 8.60 years. USD before tax and FX.", scenarios=points,
    growth_pct_for_nominal_break_even=solve(price),
    growth_pct_for_break_even_after_time=solve(price+time_charge),
    growth_pct_for_term_average_target_after_time=solve(price+time_charge+target),
    flat_pre_friction_receipts_needed_annually_after_time=round(float((price+time_charge+target)/(years*D(".98"))),2),
    net_first_year_receipts_under_all_growth_scenarios=4549.16,
    plan_sha256=sha256((p/"GrowthPlan.md").read_bytes()).hexdigest(),
    code_sha256=sha256((p/"growth.py").read_bytes()).hexdigest())
(p/"Growth.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
print(result)
