"""Independent PIP-65 comparison. All execution arithmetic is exact integer or rational."""
from __future__ import annotations
from bisect import bisect_left
from collections import Counter
from fractions import Fraction as Q
from math import ceil,floor
from pathlib import Path
import csv,io,json,sys
if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
        sys.dont_write_bytecode and sys.flags.no_site):
    raise SystemExit("Use Python 3.12 -I -B -S")
sys.path.insert(0,str(Path(__file__).resolve().parent))
import archive as a

def network(usd_per_sol,lamports=50000):
    return ceil(usd_per_sol*lamports/1000)

def targets(sol,flagged):
    base=network(sol,767350 if flagged else 754475)
    return {"reuse":0,"target":base,"target_bridge":base+network(sol,754475)}

def entry_tests(sol,minimum):
    cap=800000
    reserved=network(sol,5_000_000)+network(sol)
    return dict(minimum=minimum,provisional=reserved,required=reserved+minimum,cap=cap,
        exact_sol_ceiling=str(Q((cap-minimum)*1000,5050000)),
        shortfall=minimum+reserved-cap,blocked=minimum+reserved>cap)

def clock(stream,due,step,cutoff=a.END):
    seconds=[r["ts"] for r in stream]
    while due<cutoff:
        i=bisect_left(seconds,due)
        found=i<len(seconds) and seconds[i]<min(due+step,cutoff)
        yield due,stream[i] if found else None
        due+=step

def prior_minute(rates,ts):
    return rates[ts-ts%60]

def signal(unit,peak,stage,cost_each):
    if unit*100<=cost_each*85:
        return "hard"
    if stage and unit*10<=9*peak:
        return "trail"
    if stage==0 and unit*5>=cost_each*6:
        return "first"
    if stage==1 and unit*5>=cost_each*7:
        return "second"
    return "hold"

def quantity(left,trigger):
    assert left>0 and trigger!="hold"
    return left if trigger in ("hard","trail") else max(1,left//2)

def enough(shares,unit_cost,net,trigger):
    if trigger in ("hard","trail"):
        return True
    assert trigger in ("first","second")
    return net*5>=shares*unit_cost*(6 if trigger=="first" else 7)

def timed(paid,account,locked,entry,exitrow,prices,source):
    assert entry["quality"]==exitrow["quality"]=="ok"
    ps=prior_minute(prices,a.ANCHOR)
    pe=prior_minute(prices,a.TIMED)
    assert ps==prior_minute(prices,entry["ts"])
    n=a.buy(paid,entry,ps)
    gross,ok=a.sell(n,exitrow,pe)
    assert ok=="ok"
    fee=network(ps)
    totalfee=fee+network(pe)
    passive=floor(floor(paid*1000/ps)*pe/1000)-paid
    ref=next(row["single"] for row in source["scenarios"] if row["case"]=="standard"
             and row["input"]==paid and row["accounts"]==account)
    result=dict(quantity=n,returned=gross,fees=totalfee,passive=passive,
        reserve=paid+locked+2*fee,locked=locked,economic=gross-paid-totalfee,
        spendable=gross-paid-totalfee-locked)
    for name,val in result.items():
        assert ref[name]==val, (name,val,ref[name])
    assert ref["result"]=="priced" and ref["budget"] and result["reserve"]<=800000
    basis=paid+locked+fee
    lower=floor(basis*Q(85,100)+fee)+1
    best=paid*97//100
    result.update(basis=basis,reverse_95=ceil(paid*Q(95,100))+2*fee,
                  best_97=best,min_pre_fee_mark=lower,possible_initial_stop_test=best>=lower)
    return result

def staged(entry,stream,prices,step,paid,ref):
    n=left=ref["quantity"]
    cost=Q(ref["basis"],n)
    high=Q(paid,n)
    log=[]
    tier=credited=charged=sold=0
    gaps=Counter()
    attempts=Counter()
    first_gap=None
    close_second=None
    strict=None
    for due,row in clock(stream,entry["ts"]+step,step):
        if not left:
            break
        x={"due":due,"observed":row["ts"] if row else None,"before":left,"tier":tier}
        log.append(x)
        mark=prior_minute(prices,row["ts"]) if row else None
        quality="missing" if not row else "no_conversion" if mark is None else row["quality"]
        if quality!="ok":
            gaps[quality]+=1
            if first_gap is None:
                first_gap=due
                strict=dict(left=left,net_received=credited-charged,
                            realized=str(credited-charged-cost*sold))
            x.update(trigger="gap",reason=quality,after=left)
            continue
        unit=Q(row["y"],1000*row["x"])*mark
        high=max(high,unit)
        trigger=signal(unit,high,tier,cost)
        x.update(trigger=trigger, mark_full_micro=str(unit*n), high_full_micro=str(high*n),
                 conversion=str(mark),after=left)
        if trigger=="hold":
            continue
        qty=quantity(left,trigger)
        gross,status=a.sell(qty,row,mark)
        tx_fee=network(mark)
        x.update(request=qty,gross=gross,assumed_fee=tx_fee)
        if status=="ok" and not enough(qty,cost,gross-tx_fee,trigger):
            status="below_tier"
        x.update(result=status)
        attempts[status]+=1
        if status!="ok":
            continue
        sold+=qty
        left-=qty
        credited+=gross
        charged+=tx_fee
        if left:
            tier+=1
        else:
            close_second=row["ts"]
        gain=Q(gross-tx_fee)-cost*qty
        x.update(net=gross-tx_fee,realized=str(gain),after=left,basis_remaining=str(cost*left))
        assert 0<=tier<=2 and sold+left==n
    realized=Q(credited-charged)-cost*sold
    remaining=cost*left
    cash_delta=credited-charged-ref["basis"]
    assert realized-remaining==cash_delta and left>=0
    assert sum(Q(e["realized"]) for e in log if "realized" in e)==realized
    full=None if left else cash_delta
    return dict(checks=len(log),gaps=dict(gaps),first_gap=first_gap,strict_at_gap=strict,
        status="closed" if not left else "open",closed_at=close_second,raw_left=left,
        sold=sold,gross=credited,exit_fees=charged,net_received=credited-charged,
        cost_remaining=str(remaining),booked_profit=str(realized),spendable_change=cash_delta,
        closed_result=full,strict_result=None if first_gap else full,
        difference_from_timed=None if left else full-ref["spendable"],
        attempts=dict(attempts),actions=[e for e in log if e["trigger"] not in ("hold","gap")],log=log)

def tests():
    assert signal(85,300,1,100)=="hard"
    assert signal(86,100,1,100)=="trail"
    assert signal(144,160,1,100)=="trail" and signal(145,160,1,100)=="second"
    assert signal(90,110,0,100)=="hold"
    assert signal(120,120,0,100)=="first" and signal(119,120,0,100)=="hold"
    assert signal(140,140,1,100)=="second" and signal(139,140,1,100)=="hold"
    assert signal(155,155,2,100)=="hold" and signal(90,100,2,100)=="trail"
    assert quantity(1,"first")==1 and quantity(9,"second")==4 and quantity(3,"hard")==3
    assert enough(3,Q(20,3),24,"first") and not enough(3,Q(20,3),23,"first")
    assert enough(3,Q(20,3),28,"second") and not enough(3,Q(20,3),27,"second")
    assert enough(5,Q(20,3),-1,"trail")
    assert a.charges(10001,[1,2,90,0])==(2,3,91,0)
    assert a.bought_base(10001,[1,2,90,0])==(9908,(1,2,90,0))
    assert network(Q("105.25"))==5263
    assert network(Q("105.28"))==5264 and targets(Q("105.28"),True)["target_bridge"]==160219
    z=[dict(ts=s) for s in (99,110,110,111,119,120,141)]
    bins=list(clock(z,100,10,141))
    assert bins==[(100,None),(110,z[1]),(120,z[5]),(130,None),(140,None)]
    assert bins[1][1] is z[1]
    assert prior_minute({120:1,180:2},179)==1 and prior_minute({120:1,180:2},180)==2
    fake=dict(x=9900,y=10000,real=100,rates=(0,0,0,0))
    assert a.sell(100,fake,Q(100))==(9,"ok")
    assert a.sell(100,dict(fake,real=99),Q(100))[1]=="reserve"
    assert a.sell(101,dict(fake,real=1000),Q(100))[1]=="impact"
    assert a.sell(100,dict(fake,rates=(10000,0,0,0)),Q(100))[1]=="nonpositive"
    # No replacement within an invalid window. Later observations can only be conditional.
    rows=[dict(fake,ts=110,quality="unusable"),dict(fake,ts=111,quality="ok"),dict(fake,ts=120,quality="ok")]
    ref=dict(quantity=100,basis=100,spendable=0)
    result=staged(dict(ts=100),rows,{60:Q(100),120:Q(100)},10,95,ref)
    assert result["first_gap"]==110 and result["closed_at"]==120 and result["strict_result"] is None
    assert result["actions"][0]["trigger"]=="hard" and result["raw_left"]==0


def generate():
    tests()
    reference=a.verify()
    conversion=a.prices()
    stream,coverage=a.sample(reference)
    entry=next(clock(stream,a.ANCHOR,60))[1]
    later=next(clock(stream,a.TIMED,60))[1]
    assert entry is not None and later is not None
    fx=prior_minute(conversion,entry["ts"])
    tests_=[entry_tests(fx,x) for x in (400000,420000)]
    assert all(r["blocked"] for r in tests_)
    runs=[]
    for ticket in (620000,420000):
        for name,deposit in targets(fx,coverage["leader"]["modern"]).items():
            ref=timed(ticket,name,deposit,entry,later,conversion,reference)
            for interval in (10,30):
                runs.append(dict(input=ticket,accounts=name,seconds=interval,timed=ref,
                                 **staged(entry,stream,conversion,interval,ticket,ref)))
    return dict(source={p.relative_to(a.ROOT).as_posix():v for p,v in a.PINS.items()},
        coverage=coverage,entry=entry["ts"],timed_sale=later["ts"],cutoff=a.END,
        provisional=tests_,runs=runs,actual_orders=0,admissible_entries=0)

def encode(z):
    return (json.dumps(z,indent=2,sort_keys=True)+"\n").encode()

def seal(data):
    extract=[]
    for r in data["runs"]:
        actions=[e for e in r["actions"] if e["result"]=="ok"]
        extract.append(dict(micro=r["input"],setup=r["accounts"],seconds=r["seconds"],
            quantity=r["timed"]["quantity"],basis=r["timed"]["basis"],checks=r["checks"],
            gaps=sum(r["gaps"].values()),attempts=len(r["actions"]),sells=len(actions),
            triggers=" ".join(x["trigger"] for x in actions),raw_left=r["raw_left"],
            gross_micro=r["gross"],exit_fees_micro=r["exit_fees"],close_second=r["closed_at"],
            strict_micro=r["strict_result"],conditional_micro=r["closed_result"],
            timed_micro=r["timed"]["spendable"],delta_micro=r["difference_from_timed"]))
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=list(extract[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(extract)
    files={"Paths.csv":stream.getvalue().encode(),"Evidence.json":encode(data)}
    for n in ("Scope.md","archive.py","replay.py"):
        files[n]=(a.HERE/n).read_bytes()
    files["Seal.json"]=encode({k:a.sha(v) for k,v in files.items()})
    for n,b in files.items():
        p=a.HERE/n
        if sys.argv[1:]==["--seal"] and not p.exists():
            with p.open("xb") as fp:
                fp.write(b)
        assert p.read_bytes()==b,n
    print(a.sha(files["Seal.json"]))
    print(stream.getvalue())

if __name__=="__main__":
    if sys.argv[1:]==["--test"]:
        tests()
        print("Fixture checks passed.")
    else:
        seal(generate())
