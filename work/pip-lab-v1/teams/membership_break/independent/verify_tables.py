"""Additional cross-check of lead hurdle tables, including the general net-income identity."""
from pathlib import Path
import sys, json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from compare import TEAM, PEER, digest, sheet
from check import save
from hurdle import PINS
PINS[TEAM/"threshold/Thresholds.csv"]="5ec8c6fa9377a1a4a5bbab74435f423254a6a6ad030351db49a5c212d04a283d"
PINS[TEAM/"threshold/Tradeoff.csv"]="fba48888f9e94721a6fdebabf865ca9596c92c9bbaed28d2c85fb48da86f5867"
PINS[HERE/"Hurdle.json"]="22b75ed0bc08d0c96720c37a6688ce66434b25b119a988c504913dd0d2357f2a"
PINS[TEAM/"Rerank.csv"]="1f4a36c0d75c480dac28c1a697cac39b68b8b29396bb31478d3b126d569a0a80"
PINS[HERE/"Disputed.json"]="404bb19ceb14043fdddb1d2b2e558cb7b2156ca5bfb8621d388ed0b3ac4dbe58"
assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert all(digest(p)==h for p,h in PINS.items())
sys.path.insert(0,str(PEER))
import replicate
values,*_=replicate.prices_and_roster()
own=json.loads((HERE/"Hurdle.json").read_bytes())["rows"]
worst=0.
comparisons=0
def test(a,b):
    global worst,comparisons
    err=abs(float(a)-float(b))
    assert err<1e-5,(a,b)
    worst=max(worst,err)
    comparisons+=1
for ref in sheet("Thresholds",TEAM/"threshold"):
    k=ref["cost"]
    a,=[r for r in own if r["cost"]==k]
    r=replicate.CHARGES[k]
    def proceeds(order,name,day1="2026-01-07",day2="2026-06-30"):
        gross=order*values[day2][name]/values[day1][name]
        return gross-r*gross-1
    nv=proceeds(7999/(1+r),"NVDA","2025-03-03","2026-01-02")
    test(a["require_first_four"]["gain_pct"],ref["required_first_four_pct_fixed_second"])
    test(a["require_second_three"]["gain_pct"],ref["required_second_three_pct_fixed_first"])
    test(a["require_equal_means"]["gain_pct"],ref["required_common_pct"])
    test(a["original"],ref["original"])
    test(a["stage_two_budget"],ref["original_january"])
    observed=float(ref["january_gross_ticket"])
    test(104000-proceeds(observed,"MU")-proceeds(observed,"NEM"),ref["required_second_three_received_fixed_first"])
    for ticket in (2000.,observed,19000.):
        two=sum(proceeds(ticket,s)-ticket*(1+r)-1 for s in ("NEM","MU"))
        other=104000-40000-(nv-8000)-two
        test(other,float(ref["general_intercept"])-float(ref["general_slope_to_subtract"])*ticket)
        if ticket==observed:
            test(other,ref["needed_other_net_at_original_ticket"])
            test(other+a["original"]-104000,ref["other_net_at_original_ticket"])
    for t in sheet("Tradeoff",TEAM/"threshold"):
        if t["cost"]!=k:
            continue
        first=nv+4*((7999/(1+r))*(1+float(t["first_four_mean_gain_pct"])/100)*(1-r)-1)
        test(first,t["first_stage_after_cost_dollars"])
        ticket=(first/5-1)/(1+r)
        rest=3*(ticket*(1+float(t["required_second_three_mean_gain_pct"])/100)*(1-r)-1)
        test(proceeds(ticket,"MU")+proceeds(ticket,"NEM")+rest,104000)
checks=0
for row in json.loads((HERE/"Disputed.json").read_bytes())["outsiders"]["rows"]:
    for ref in sheet("Rerank"):
        if int(ref["signal_year"])+1!=row["year"]:continue
        key="original_plus" if ref["basis"]=="original" else "filtered_plus"
        if ref["outsider_scope"]!="december":
            if ref["basis"]=="filtered":continue
            key="outsider_full_only"
        assert row[key]["selected"]==ref["conditional_five"].split("+")
        assert row[key]["displaced"]==sorted(ref["displaced"].split("+"))
        checks+=1
assert checks==33 and comparisons==42
print(save("Matched.json",dict(issuer_lists=checks,hurdle_comparisons=comparisons,maximum_error=worst,
    script=digest(Path(__file__)),specific_inputs={str(p.name):v for p,v in PINS.items() if p.name in
    ["Thresholds.csv","Tradeoff.csv","Rerank.csv","Hurdle.json","Disputed.json"]})))
