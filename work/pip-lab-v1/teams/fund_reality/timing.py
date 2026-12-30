"""After-result timing and pace tests. No outside resources."""
from pathlib import Path
from decimal import Decimal as D, getcontext, ROUND_CEILING
import sys
import itertools
import math
import json
import hashlib

ROOT=Path(__file__).resolve().parent
getcontext().prec=56
read=lambda k: json.loads((ROOT/k).read_bytes(),parse_float=D)
sha=lambda k: hashlib.sha256((ROOT/k).read_bytes()).hexdigest()
money=lambda x:float(round(x,2))
SEED, BILL, YEAR, HALF=D(40000),D(4000),D(48000),D("0.00005")


def liability(path):
    # Free funding until each December. Permit liquidation to zero.
    def capital(sale_early):
        due=D(0)
        for r,early in zip(reversed(path), reversed(sale_early),strict=True):
            due=due/r+YEAR if early else (due+YEAR)/r
        return due
    optimal=[f<1 for f in path]
    best=capital(optimal)
    gross=[capital(pattern) for pattern in itertools.product([True,False],repeat=len(path))]
    assert best==min(gross)
    remain=best
    for f,first in zip(path,optimal,strict=True):
        remain=(remain-YEAR)*f if first else remain*f-YEAR
        assert remain>=-D("1e-38")
    assert abs(remain)<D("1e-38")
    return best,len(gross)


def fully_spent(x,xs):
    liquid=0
    paid=[]
    for r in xs:
        # x denotes position after proportional cost, before fixed exit cost.
        if x==0:
            paid.append(0)
        elif x-1<YEAR:
            n=int((x-1)//BILL)
            paid.append(n)
            liquid=x-1-BILL*n
            x=0
        else:
            x=(x-YEAR-1)*r
            paid.append(12)
    assert x==0 and D(0)<=liquid<BILL
    first=next(i for i,v in enumerate(paid) if v<12)
    return {"bills":sum(paid),"first_miss":f"{2016+first}-{paid[first]+1:02}","remaining_cash":money(liquid)}


def deposits(save,pivot,side,spend):
    total_growth=math.prod(save)
    rate=(1-side)/(1+side)
    existing=(SEED-1)*rate*total_growth
    # Restore same amount after ten annual sales. Check other conditions directly.
    annual_sale=(YEAR+1)
    initial=annual_sale*sum(D(1)/math.prod(spend[:n],start=D(1)) for n in range(10))/(1-1/math.prod(spend))
    assert (initial-1).quantize(D("0.01"),rounding=ROUND_CEILING)==pivot
    sequence=sum(math.prod(save[i+1:],start=D(1)) for i in range(15))
    amount=(D(1)+(initial-existing)/(rate*sequence)).quantize(D("0.01"),rounding=ROUND_CEILING)
    for gap in (D("0"),D("-0.01")):
        x=(SEED-1)/(1+side)
        for r in save:
            x=x*r+(amount+gap-1)/(1+side)
        saved=x*(1-side)-1
        for r in spend:
            x-=annual_sale/(1-side)
            assert x*(1-side)-1>=SEED
            x*=r
            assert x*(1-side)-1>=SEED
        surplus=x*(1-side)-1-saved
        assert (surplus>=0)==(gap==0)
        if gap==0:wealth=saved
    return {"annual_added":money(amount),"total_new_cash":money(15*amount),"total_contributed":money(SEED+15*amount),
            "purchase_count":16,"portfolio_at_spending":money(wealth),"net_growth_before_spending":money(wealth-15*amount-SEED)}

def evaluate(raw,results):
    xs=[D(y)/10000 for k in ("annual_2001_2010","annual_2011_2015","annual_2016_2025") for y in raw[k]]
    data={}
    for label,adjust in (("published",D(0)),("all_high",HALF)):
        s=[x+adjust for x in xs]
        capital,tries=liability(s[15:])
        available=SEED*math.prod(s[:15])
        data["ideal_"+label]={"need_at_spending":money(capital),"available":money(available),
        "gap":money(capital-available),"max_monthly_at_exhaustion":money(BILL*available/capital),
        "all_boundary_choices_checked":tries}
    for case,side,drag in (("base",D("0.0005"),D(0)),("adverse",D("0.002"),D("0.005"))):
        nets=[r*(1-drag) for r in xs]
        unit=(SEED-1)*(1-side)/(1+side)
        initial=unit*math.prod(nets[:15])
        base=results["hold"][case]
        cap=results["bills"][case+"_recorded"]["limits"]["recover_minimum_start"]
        mincap=results["bills"][case+"_poor_start"]["limits"]["recover_minimum_start"]
        local=data[case]={}
        selected=nets[15:]
        poor=selected.copy()
        poor.insert(0,poor.pop(poor.index(min(poor))))
        local["no_floor"]=fully_spent(initial,selected)
        local["annual_savings"]=deposits(nets[:15],cap,side,selected)
        local["poor_sequence_savings"]=deposits(nets[:15],mincap,side,poor)
        years=[unit*math.prod(nets[:i+1])-1 for i in range(25)]
        assert all(round(y,2)==q for y,q in zip(years,base["yearly_marks"],strict=True))
        gains={i+2001:years[i]-years[i-1] for i in range(15,25)}
        local["changes"]={str(i):money(x) for i,x in gains.items()}
        for i,gain in gains.items():
            j=i-2001
            candidates=[unit*math.prod((r+q)*(1-drag) for r in xs[:j])*((xs[j]+d)*(1-drag)-1)
                        for q,d in itertools.product([-HALF,HALF],repeat=2)]
            assert (min(candidates)>=YEAR)==(max(candidates)>=YEAR)==(gain>=YEAR)
        for n in (10,5):
            years0=range(2026-n,2026)
            best=max(years0,key=gains.get)
            low=min(years0,key=gains.get)
            earned=years[-1]-years[-1-n]
            assert abs(earned-sum(gains[i] for i in years0))<D("1e-35")
            local[f"last{n}"]={"total":money(earned),"mean_monthly":money(earned/(12*n)),
                "hit_years":[i for i in years0 if gains[i]>=YEAR],"losing_years":[i for i in years0 if gains[i]<0],
                "best_year":best,"best_gain":money(gains[best]),"worst_year":low,"worst_gain":money(gains[low]),
                "excluding_largest_dollar_change_mean":money((earned-gains[best])/(12*(n-1)))}
        assert local["last10"]["mean_monthly"]==float(base["last_10_continuing_average"])
        muted=xs[15:].copy()
        k=muted.index(max(muted))
        muted[k]=D(1)
        end=initial*math.prod(r*(1-drag) for r in muted)-1
        local["muted"]={"year":2016+k,"ending":money(end),"mean_monthly10":money((end-initial+1)/120)}
    return data

def run():
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
    seal=read("TimingLock.json")
    assert seal["sha256"].lower()==sha("TimingPlan.md") and seal["results"].lower()==sha("Results.json")
    assert read("Inputs.json")["hashes"]["Factors.json"]==sha("Factors.json")
    assert sha("timing.py")==read("TimingCode.json")["sha256"].lower()
    r=read("Results.json")
    outcome={k:evaluate(read("Factors.json")[k],r[k]) for k in ("IJS","IJR")}
    content=(json.dumps(outcome,indent=2)+"\n").encode()
    target=ROOT/"Timing.json"
    if target.exists():
        assert content==target.read_bytes()
    else:
        assert sys.argv[1:]==["publish"]
        with target.open("xb") as f:f.write(content)
    print("Matched 100 marks, 40 annual gain classifications and 4,096 boundary-choice checks.")
    print("Verified each of eight contribution cases and a one-cent lower failure.")


if __name__=="__main__":
    run()
