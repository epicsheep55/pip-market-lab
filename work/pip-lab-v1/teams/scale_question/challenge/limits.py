"""Upper bounds for additional symmetric slippage with fixed fees held constant."""
from fractions import Fraction
from pathlib import Path
import math
import runpy

HERE=Path(__file__).resolve().parent
mechanics=runpy.run_path(str(HERE/"account.py"))
require,CASES,RATES,WINDOWS,pre,select,cash_bound=[mechanics[x] for x in
    ("require","CASES","RATES","WINDOWS","pre","select","cash_bound")]
MODES=("all","sale","month")


def monotone():
    result={}
    for p in sorted({case[1] for case in CASES.values()}):
        prev=p
        for q in range(1,1000001):
            cur=p*((1000000-q)/1000000)**2
            require(0<=cur<prev,"effective multiplier must strictly decrease")
            prev=cur
        result[str(p)]=1000000
    return result


def moment(account,original,fee,mode,q):
    trades=original["sales"]
    values=[pre(account[1],q,float.fromhex(s["ratio_hex"]))-2*fee for s in trades]
    keep,drop,label=select(values,[s["sale_month"] for s in trades],mode)
    retained=[values[i] for i in keep]
    times=[trades[i]["decision"] for i in keep]
    net=sum(retained)
    require(net==sum(values)-drop,"change after removal")
    if mode=="sale" and label is not None:
        label=trades[label]["decision"]
    budget=cash_bound(retained,times,account,fee)
    return dict(q=q,n=len(retained),net=net,removed_key=label,removed=drop,
                funded=budget["budget_end"] is not None,first_failure=budget["first_failure"])


def limit(account,original,mode,start,fee):
    evaluate=lambda q:moment(account,original,fee,mode,q)
    base=evaluate(start)
    if base["net"]<=0:
        top=None
        fail=base
    else:
        # Double the adverse step until the sign flips, then isolate one hundredth of one bp.
        step=1
        top=base
        while True:
            fail=evaluate(min(start+step,1000000))
            if fail["net"]<=0:
                break
            require(fail["q"]<1000000,"entire principal lost")
            top=fail
            step*=2
        while fail["q"]-top["q"]>1:
            mid=evaluate((top["q"]+fail["q"])//2)
            if mid["net"]>0:
                top=mid
            else:
                fail=mid
        require(top["net"]>0>=fail["net"] and top["q"]+1==fail["q"],"slippage boundary")
    # No monotonicity assumption for funding after a changing omission.
    funded=top
    while funded is not None and not funded["funded"]:
        funded=evaluate(funded["q"]-1) if funded["q"]>start else None
    return dict(mode=mode,original_q=start,cap_q=None if top is None else top["q"],
                extra_q=None if top is None else top["q"]-start,at_cap=None if top is None else top["net"],
                fail_q=fail["q"],at_failure=fail["net"],at_start=base,passing=top,failure=fail,
                funded_cap_q=None if funded is None else funded["q"])


def compare(periods,paths):
    limits,shared={},{}
    for case,account in CASES.items():
        for rate,(start,fee) in RATES.items():
            for mode in MODES:
                key="|".join((case,rate,mode))
                per_window={}
                for w,inputs in periods.items():
                    r=limit(account,inputs,mode,start,fee)
                    require(r["at_start"]["net"]==paths["|".join((w,case,rate))]["omissions"][mode]["net"],
                            "base arithmetic")
                    per_window[w]=r
                    limits[w+"|"+key]=r
                if any(v["cap_q"] is None for v in per_window.values()):
                    shared[key]=dict(original_q=start,common_cap=None,common_funded_cap=None,
                                     common_extra=None,at_common=None)
                    continue
                cap=min(v["cap_q"] for v in per_window.values())
                for q in range(cap,start-1,-1):
                    both={w:moment(account,z,fee,mode,q) for w,z in periods.items()}
                    require(all(v["net"]>0 for v in both.values()),"nonmonotone win")
                    if all(v["funded"] for v in both.values()):
                        shared[key]=dict(original_q=start,common_cap=cap,common_funded_cap=q,
                                         common_extra=q-start,at_common=both)
                        break
                else:
                    shared[key]=dict(original_q=start,common_cap=cap,common_funded_cap=None,
                                     common_extra=None,at_common=None)
    return limits,shared


def liquidity():
    """Invented prices, no external market data. Same historical prints and top levels."""
    # Prices and USD paid in cents to keep all quantities rational.
    prints=((10000,100),(10100,50),(9900,80),(10000,40))
    prices=[k for k,v in prints]
    common=dict(open_cents=prices[0],high_cents=max(prices),low_cents=min(prices),
                close_cents=prices[-1],quantity=sum(v for _,v in prints),
                turnover_cents=sum(k*v for k,v in prints),trades=len(prints))
    top_qty=Fraction(62,100)
    top_ask,top_bid=10001,9999
    examples={}
    for name,ask,bid in (("near",10002,9998),("far",10200,9800)):
        by_size={}
        for paid in (62,310000):
            top=min(Fraction(paid,top_ask),top_qty)
            rest=(paid-top*top_ask)/ask
            acquired=top+rest
            require(rest<100 and top*top_ask+rest*ask==paid,"hypothetical purchase cost")
            sold_top=min(acquired,top_qty)
            received=sold_top*top_bid+(acquired-sold_top)*bid
            require(0<received<paid,"hypothetical sale")
            by_size[str(paid)]=dict(acquired_exact=str(acquired),sold_exact=str(acquired),
                retained_cents_exact=str(received),loss_dollars=float((paid-received)/100),
                round_trip_loss_bp=float(10000*(1-received/paid)))
        examples[name]=dict(deeper_ask_cents=ask,deeper_bid_cents=bid,by_size_cents=by_size)
    near=examples["near"]["by_size_cents"]
    far=examples["far"]["by_size_cents"]
    require(near["62"]==far["62"] and near["310000"]["loss_dollars"]<far["310000"]["loss_dollars"],
            "depth example")
    return dict(scope="invented static snapshots, no venue inference and no modeled charges",
                common_prior_prints=prints,common_prior_hour=common,shared_best_ask_cents=top_ask,
                shared_best_bid_cents=top_bid,quantity_each_top_level=str(top_qty),
                quantity_each_deeper_level=100,examples=examples)


def fixtures():
    checks=[]
    def example(name,value):
        require(value,name)
        checks.append(name)
    def fail(name,fn,*args):
        try:
            fn(*args)
        except ValueError:
            checks.append(name)
            return
        raise ValueError("accepted "+name)
    sell=mechanics["src"]["first_close"]
    H=3600
    bars={H*k:(100.,99.) for k in range(1,26)}
    example("Default delay and timed sale ignore sale low",sell(0,{**bars,25*H:(105.,1.)})==(25*H,"time",1.05))
    example("Touch in purchase hour",sell(0,{**bars,H:(100.,85.)})==(H,"stop",.85))
    example("Adverse opening gap",sell(0,{**bars,2*H:(70.,66.)})==(2*H,"stop",.70))
    example("First hit wins over later absence",sell(0,{**bars,2*H:(90.,81.),4*H:None})==(2*H,"stop",.85))
    for t in (H,2*H,25*H):
        fail("Missing required bar "+str(t),sell,0,{**bars,t:None})
    fail("Missing SOL coverage",mechanics["src"]["passive"],0,26*H,{**bars,3*H:None})
    fail("Invalid price",sell,0,{**bars,H:(float("nan"),99.)})
    fail("Invalid slippage",pre,620000,1000001,1.)
    fail("Negative amount",pre,-1,0,1.)
    small=CASES["small"]
    example("Original ceiling rejects large ticket",cash_bound([1],[0],(40000000000,3100000000,820000),3100)
            ["budget_end"] is None)
    example("Counterfactual ceiling admits same amount initially",cash_bound([1],[0],CASES["scaled"],3100)
            ["budget_end"]==40000000001)
    d=[1,2,3,4]
    example("Exactly enough",cash_bound([-600000]*3+[10],d,small,0)["budget_end"]==6200010)
    example("Future profit cannot fill earlier shortfall",cash_bound([-600001]*3+[500000],d,small,0)
            ["first_failure"]["decision"]==4)
    example("Both fees reserved",cash_bound([-600000]*3+[10],d,small,1)["budget_end"] is None)
    dates=["m1","m1","m2","m3"]
    example("Earliest equal sale",select([1,5,5,1],dates,"sale")==([0,2,3],5,1))
    example("Earliest equal month",select([2,3,5,0],dates,"month")==([2,3],5,"m1"))
    example("No positive month",select([-2,-3,-8,-6],dates,"month")==([0,1,2,3],0,None))
    example("Literal best of losing months",select([-2,-3,-8,-6],dates,"literal")==([2,3],-5,"m1"))
    trades=[dict(symbol="A",buy_month="m1",sale_month="m2"),dict(symbol="B",buy_month="m2",sale_month="m3")]
    led=mechanics["months"](trades,["m1","m2","m3"],[80000,80001],small,3100)
    example("Open debit crosses month",led[0]["cash_end"]==7376900 and led[0]["net"]==0 and led[0]["open_cost"]==623100)
    example("Equality is separate",led[1]["exactly_one"] and led[1]["exactly_fixed"] and not led[1]["above_one"])
    example("Different 1 percent bases",led[2]["above_fixed"] and not led[2]["above_one"])
    one=dict(sales=[dict(decision=1,sale_month="a",ratio_hex=float(1.001).hex())])
    threshold=limit(small,one,"all",0,0)
    example("Neighboring cost tick",threshold["at_cap"]>0>=threshold["at_failure"] and
            threshold["cap_q"]+1==threshold["fail_q"])
    no_gain=limit(small,one,"sale",0,0)
    example("Removing sole win yields tie",no_gain["cap_q"] is None and no_gain["at_failure"]==0)
    a,b=(pre(p,0,1.)-2*3100 for p in (small[1],CASES["scaled"][1]))
    example("A flat trade loses the same fixed amount at either size",a==b==-6200 and b-5000*a==2*4999*3100)
    return dict(checks=checks,verified_decreasing_steps=monotone())
