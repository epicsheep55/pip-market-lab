"""Saved public evidence inventory. No network, clock, credentials or app."""
import csv,json
from collections import Counter
from pathlib import Path
from fractions import Fraction as Q
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
LIMIT=Q(82,100)
UNIT=Q(1,1_000_000)
def read_csv(path):
    with (ROOT/path).open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))
def inventory():
    saved=json.loads((ROOT/"work/pip-market-qa/check-c2.json").read_text("utf-8-sig"),parse_float=Q)["events"]
    replay=read_csv("outputs/Pip-Market-Replay/Reviews.csv")
    first=read_csv("outputs/Pip-Markets/Eight.csv")
    marked=[e for e in saved if e["state"]=="measured"]
    assert all(900<=e["mark"]-e["at"]<=1080 for e in marked)
    cycles=Counter(r["cycle"] for r in replay)
    if max(cycles.values())!=1:raise ValueError("Review matching logic for repeated cycles")
    starts=Counter(e["at"] for e in saved)
    ratios=[e["bid"]/e["ask"] for e in marked]
    windows=sorted((e["mark"],e["at"]) for e in marked)
    boundary=-1
    picked=0
    for out,at in windows:
        if at>=boundary:
            picked+=1
            boundary=out
    def nmicro(x):return -(-x//UNIT)
    return {
        "spot":{"flags":len(saved),"unique_starts":len(starts),"start_multiplicities":dict(Counter(starts.values())),
        "measured":len(marked),"pending":len(saved)-len(marked),"max_nonoverlap":picked,
        "minimum_exceeds_cap":sum(e["minimum"]>LIMIT for e in saved),
        "below_threshold":sum(e["yes"]<10 for e in saved),
        "entry_same_team_peers":sum(k>1 for k in Counter((e["at"],e["team"]) for e in saved).values()),
        "gross_wins":sum(r>1 for r in ratios),"light_wins":sum(r*Q(998,1000)>1 for r in ratios),
        "stress_wins":sum(r*Q(995,1000)>1 for r in ratios),
        "minimum_start_for_worst_actual_bid_micro_excluding_lots_fees":max(nmicro(max(e["minimum"],e["minimum"]*e["ask"]/e["bid"])) for e in marked),
        "minimum_start_for_15pct_decline_micro_excluding_lots_fees":nmicro(Q(5)/Q("0.85"))},
        "first_eight":{"n":len(first),"starts":len(set(r["snapshot_utc"] for r in first)),
                  "minimum_exceeds_cap":sum(Q(r["minimum_usdt"])>LIMIT for r in first)},
        "solana":{"n":len(replay),"cycles":len(cycles),"same_cycle_controls":sum(k>1 for k in cycles.values()),
                  "resized_changed":sum(Q(r["screen_usdc"])!=Q(r["resized_usdc"]) for r in replay),
                  "fresh_size_needed":sum(r["one_new_account"]=="fresh size required" for r in replay),
                  "exact_routes_with_matched_peer":0},
    }

def separate(entry,gross0,fee0,gross1,fee1,ref_ratio):
    # Gross per-route means minimum proceeds after embedded fees only.
    if any(x is None for x in (entry,gross0,fee0,gross1,fee1,ref_ratio)): return None
    instant=gross0-fee0-entry
    market=gross0*(ref_ratio-1)
    route=gross1-gross0*ref_ratio
    extras=fee0-fee1
    actual=gross1-fee1-entry
    assert instant+market+route+extras==actual
    return {"initial_drag":instant,"price":market,"route_vs_price":route,"external_cost_change":extras,"total":actual}
def win_bounds(wins,ties,losses,unknown):
    assert min(wins,ties,losses,unknown)>=0
    n=wins+ties+losses+unknown
    return (Q(wins,n),Q(wins+unknown,n)) if n else None
def bounded_difference(x,y,floor,ceiling):
    assert floor<ceiling
    def arm(a):
        if a is None:return floor,ceiling
        v=min(ceiling,max(floor,a))
        return v,v
    lo,hi=arm(x)
    lo2,hi2=arm(y)
    return lo-hi2,hi-lo2

def main():
    obs=inventory()
    assert obs["spot"]["max_nonoverlap"]==4 and obs["spot"]["minimum_exceeds_cap"]==23
    assert obs["solana"]["fresh_size_needed"]==7
    assert win_bounds(0,0,0,0) is None and win_bounds(2,1,2,3)==(Q(1,4),Q(5,8))
    assert bounded_difference(None,None,-1,1)==(-2,2)
    assert bounded_difference(None,Q(1,4),-1,1)==(Q(-5,4),Q(3,4))
    assert bounded_difference(Q(1,4),None,-1,1)==(Q(-3,4),Q(5,4))
    entry=Q("0.77375738150")
    fee=Q("0.0030645")
    bridge=Q("0.04624177275")
    gross=Q("0.700528")
    assert separate(entry,gross,fee,None,fee,Q(1)) is None
    cases={}
    for name,close,exit_fee,ratio in [("flat",gross,fee,Q(1)),("extra_bridge",gross,fee+bridge,Q(1)),
            ("price_up_route_worse",Q("0.706660"),fee,Q("1.02"))]:
        detail=separate(entry,gross,fee,close,exit_fee,ratio)
        assert separate(entry,gross,fee*2,close,exit_fee,ratio)["total"]==detail["total"]
        cases[name]={k:round(float(v),12) for k,v in detail.items()}
    report=json.dumps({"observed":obs,"synthetic_illustrations_usd":cases},indent=2)+"\n"
    (HERE/"paired.json").write_text(report,encoding="utf-8")
    print(report)
if __name__=="__main__":main()
