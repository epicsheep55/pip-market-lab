"""Adverse examples and independent discrete enumeration. No market data."""
from itertools import product
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
source=runpy.run_path(str(HERE/"sources.py"))
money=runpy.run_path(str(HERE/"arithmetic.py"))
domain=runpy.run_path(str(HERE/"envelope.py"))
require,H,P=(source[k] for k in ("require","HOUR","P"))


def test():
    checked=[]
    def affirm(label,condition):
        require(condition,label)
        checked.append(label)
    def reject(label,fn,*args):
        try:
            fn(*args)
        except ValueError:
            checked.append(label)
            return
        raise ValueError("admitted "+label)
    outcome=source["outcome"]
    bars={k*H:(100.,99.) for k in range(1,14)}
    bars[13*H]=(108.,40.)
    affirm("Ignore sale-hour low",outcome(bars,0,12)==("time",13*H,1.08))
    def alternate(t,x):
        return outcome({**bars,t*H:x},0,12)
    affirm("Opening absent",alternate(1,None)==("canceled",H,None))
    affirm("Held hour absent",alternate(7,None)==("unresolved",7*H,None))
    affirm("Exit absent",alternate(13,None)==("unresolved",13*H,None))
    affirm("Entry low exactly 85 percent",alternate(1,(100.,85.))==("stop",H,.85))
    affirm("Opening gap is worse",alternate(7,(80.,75.))==("stop",7*H,.8))
    affirm("Stop precedes later gap",outcome({**bars,3*H:(90.,80.),4*H:None},0,12)==("stop",3*H,.85))
    affirm("Missing first hour precedes later stop",outcome({**bars,3*H:None,4*H:(90.,80.)},0,12)==
           ("unresolved",3*H,None))
    affirm("Count missing passive hours but preserve endpoints",source["passive"]({**bars,5*H:None},0,14*H)==
           (1.08,1))
    affirm("Missing SOL endpoint",source["passive"]({**bars,13*H:None},0,14*H)==(None,1))
    for n,g,status in [(99,0,"SHORT"),(100,0,"ELIGIBLE"),(100,1,"UNRESOLVED"),(112,1,"UNRESOLVED")]:
        affirm(f"Coverage {n}/{g}",source["class_of"](n,g)==status)
    for bad in [(0.,0.),(90.,100.),(float("nan"),0.),(float("inf"),1.),(1.,float("nan"))]:
        reject("Malformed bar "+str(bad),alternate,6,bad)
    for bad in (0.,-1.,float("inf"),float("nan")):
        reject("Invalid ratio "+str(bad),source["prefee"],bad,20)
    for bad in (-1,51,True,20.0):
        reject("Invalid rate "+str(bad),source["multiplier"],bad)
    event=[0,"BTC",P,"time",13*H,source["prefee"](1.08,20)-6200,source["prefee"](1.08,50)-12400]
    def verify(row,prior=-1,until=14*H,prices=None):
        return source["check_event"](row,0,until,prior,12,{"BTC":bars if prices is None else prices})
    affirm("Well-formed event",verify(event)==1.08)
    for j,x in [(0,H),(1,"ETH"),(2,P-10000),(2,float(P)),(3,"stop"),(4,12*H),(5,0),(6,1)]:
        pair=event.copy()
        pair[j]=x
        reject("Malformed event field "+str(j)+" "+str(x),verify,pair)
    reject("Decision during earlier sale hour",verify,event,0)
    reject("Scheduled close outside period",verify,event,-1,13*H)
    reject("Proceeds after missing price",verify,[0,"BTC",P,"unresolved",3*H,0,None],-1,14*H,
           {**bars,3*H:None})
    reject("Negative fee",money["fits"],8000000,-1)
    reject("Fractional fee",money["fits"],8000000,1.1)
    reject("Duplicate decision",money["replay"],[1,2],[4,4],0)
    reject("Missing amount",money["replay"],[None],[4],0)
    reject("Missing passive comparison",money["strict_limits"],[1,2],[4,5],None)
    affirm("Exactly enough for both fees",money["fits"](6262000,3100))
    affirm("One unit less cash blocked",not money["fits"](6261999,3100))
    affirm("Absolute order maximum",money["fits"](10000000,100000) and not money["fits"](10000000,100001))
    d=[1,2,3,4]
    cap=money["funding"]([-600000]*3+[1000000],d)
    affirm("Only zero fee affordable",cap["cap"]==0 and cap["beyond"]["blocked_decision"]==4)
    cap=money["funding"]([-600001]*3+[1000000],d)
    affirm("Subsequent gain cannot fund its own purchase",cap["cap"] is None and cap["beyond"]["closed"]==3)
    money_case=lambda values,sol:money["calendar"](values,d[:len(values)],sol)
    q=money_case([0,0,0],0)
    affirm("Zero cash change fails",q["full"]["cash"]["cap"] is None and q["omitted"]["n"]==3)
    q=money_case([0,0,1],0)
    affirm("One-unit cash win",q["full"]["cash"]==dict(cap=0,at=1,beyond=-5))
    q=money_case([3,3,3],5)
    affirm("Tie with passive while cash is positive",q["full"]["joint"]==dict(cap=0,at=4,beyond=0))
    affirm("First equal gain removed",q["first_best_decision"]==1 and q["omitted"]["n"]==2)
    q=money_case([3,3,3],4)
    affirm("One unit over passive",q["full"]["joint"]==dict(cap=1,at=1,beyond=-3))
    q=money_case([100,100,100],0)
    affirm("Fixed deletion and conditional funding differ",q["omitted"]["budget"]["cap"]>
           q["conditional_budget"]["largest"]==q["full"]["budget"]["cap"])
    z=money["named"]([100,100,100],d[:3],0,50)
    affirm("No winner at tie",z["removed_n"]==3 and z["removed_decision"] is None)
    z=money["named"]([100,100,100],d[:3],0,49)
    affirm("Winner at one lower fee",z["removed_n"]==2 and z["removed_decision"]==1)
    # Independent brute-force monetary comparisons, no closed-form ceiling in the oracle.
    enumerated=0
    for n in (3,4):
        for xs in product((-4,0,3,8),repeat=n):
            for sol in (-3,0,5):
                q=money_case(list(xs),sol)
                for label in ("full","omitted"):
                    possible={k:[] for k in ("cash","sol","joint")}
                    for f in range(13):
                        payments=[x-2*f for x in xs]
                        if label=="omitted" and max(xs)>0:
                            payments.remove(max(payments))
                        clear=sum(payments)>0
                        beat=sum(payments)>sol-2*f
                        for k,passes in (("cash",clear),("sol",beat),("joint",clear and beat)):
                            if passes:
                                possible[k].append(f)
                    for target,candidates in possible.items():
                        require(q[label][target]["cap"]==max(candidates,default=None),"enumerated threshold")
                        enumerated+=1
    # A flat lead from zero-cost relative arithmetic can improve by one tick close to a passive floor.
    centre=domain["bits"](620000.)
    pairs=[([.99123,1.00873,1.00001],1.)]
    just_below=domain["at"](centre-1,pairs)["full"][1]
    endpoint=domain["at"](centre,pairs)["full"][1]
    affirm("Rounded relative margin can rise when prices worsen",just_below==endpoint+1)
    values_checked=0
    for span in (1,8,64,512,4096):
        for bundle in (pairs,pairs+[([1.01,1.02,1.05],.9)]):
            lo,hi=centre-span,centre+span
            cells=set()
            for _,ratio in bundle:
                cells.update(domain["partition"](lo,hi,ratio))
            actual=domain["maxima"](sorted(cells),bundle)
            reference=domain["maxima"](range(lo,hi+1),bundle)
            require(actual==reference,"flawed binary partition")
            values_checked+=hi-lo+1
    return dict(synthetic_checks=checked,enumerated_thresholds=enumerated,coefficients_enumerated=values_checked,
                rounding_example=dict(at_zero_fee=endpoint,one_coefficient_tick_lower=just_below))
