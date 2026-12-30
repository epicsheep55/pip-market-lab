"""Independent two-stage cash-flow bisection. Each trade incurs fixed and proportional costs."""
from decimal import Decimal as D, getcontext
from pathlib import Path
import sys
import json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from compare import digest, sheet, PEER, PINS, LAB
from check import save

getcontext().prec=46
LOTS=PEER.parent/"results/ChallengeLots.csv"
PINS[LOTS]="d86f57a60551ef6bfcfb8d009f0c167f61b16d2cb4550deb7986b516ad50f05e"
PINS[HERE/"HurdlePlan.md"]="a88797dc46e969d520e95d3ed915927e3cb4e3c8f677551a03d1c233d7617867"
PINS[HERE/"compare.py"]="a0c79f2c802ff65a531480317fcb0b3171a925c5ac6f7e246ec4565ef34e9573"
PINS[HERE/"check.py"]="4ebb59a4345d9f4a1f1567b3ddd6895ac3ebaf39edc43bb07283b479c6accfb0"

def solve(which,rate,rows,values,reference):
    first,second={},{}
    periods=[("2025-03-03","2026-01-02"),("2026-01-07","2026-06-30")]
    for r in rows:
        assert r["buys"]==r["sales"]=="1"
        s=r["ticker"]
        i=periods.index((r["entered"],r["exited"]))
        purchase=(D(r["spent"])-1)/(1+rate)
        sale=(D(r["received"])+1)/(1-rate)
        assert abs(D(r["fees"])-(2+rate*(purchase+sale))) < D("1e-9")
        observed=values[r["exited"]][s]/values[r["entered"]][s]
        assert abs(float(sale/purchase)-observed)<1e-10
        (first,second)[i][s]=sale/purchase
    assert len(rows)==10 and len(first)==len(second)==5 and not first.keys() & second.keys()
    assert set(first)=={"NVDA","AVGO","META","WMT","NFLX"} and set(second)=={"MU","NEM","GE","CVS","INTC"}

    def stage(opening,basket):
        assert len(basket)==5 and opening/5 >= 25
        ticket=(opening/5-1)/(1+rate)
        proceeds=[]
        for growth in basket:
            gross=ticket*growth
            proceeds.append(gross-gross*rate-1)
        return sum(proceeds)

    def run(a=None,b=None):
        f=first.values() if a is None else [first["NVDA"]]+[a]*4
        g=second.values() if b is None else [second["MU"],second["NEM"]]+[b]*3
        return stage(stage(D("40000"),f),g)
    assert abs(run()-D(reference)) < D("1e-6")
    assert abs(stage(D("40000"),first.values())-sum(D(r["spent"]) for r in rows if r["entered"]==periods[1][0])) < D("1e-6")
    def cutoff(fn):
        lo,hi=D(".1"),D("8")
        target=D("104000")
        assert fn(lo)<target<fn(hi)
        for _ in range(120):
            mid=(lo+hi)/2
            if fn(mid) >=target:
                hi=mid
            else:
                lo=mid
        assert fn(lo)<target<=fn(hi) and abs(fn(hi)-target)<D("1e-25")
        assert fn(hi-D(".0001")) < target < fn(hi+D(".0001"))
        return dict(ratio=float(hi),gain_pct=float(100*(hi-1)),one_bp_lower=float(fn(hi-D(".0001"))),
                    one_bp_higher=float(fn(hi+D(".0001"))))
    return dict(cost=which, original=float(run()), stage_two_budget=float(stage(D("40000"),first.values())),
                first_four_actual_mean=float(sum(x for k,x in first.items() if k!="NVDA")/4),
                second_three_actual_mean=float(sum(x for k,x in second.items() if k not in {"MU","NEM"})/3),
                require_first_four=cutoff(lambda x:run(a=x)), require_second_three=cutoff(lambda x:run(b=x)),
                require_equal_means=cutoff(lambda x:run(a=x,b=x)),flat_replacements=float(run(D(1),D(1))))

def main():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    assert all(digest(p)==h for p,h in PINS.items())
    sys.path.insert(0,str(PEER))
    import replicate as peer
    values,*_=peer.prices_and_roster()
    filt=lambda r:r["start"]=="2025-03" and r["strategy"]=="drift"
    reference={r["cost"]:r["cash"] for r in sheet("Accounts",PEER) if filt(r) and r["months"]=="16"}
    data=[r for r in sheet("ChallengeLots",LOTS.parent) if filt(r)]
    output=[]
    for which,rate in (("standard",D(".0005")),("stress",D(".002"))):
        rows=[r for r in data if r["cost"]==which]
        output.append(solve(which,rate,rows,values,reference[which]))
    record=dict(inputs={p.relative_to(LAB).as_posix():h for p,h in PINS.items()},script=digest(Path(__file__)),
                assumptions="All five names replaced. Separate gross stage ratios, no annualization or overlapping holdings.",
                rows=output)
    print(save("Hurdle.json",record))
    print(json.dumps(output,indent=2))

if __name__=="__main__":
    main()
