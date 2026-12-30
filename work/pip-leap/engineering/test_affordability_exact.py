"""Synthetic tests only. Run as a script in this folder. No external inputs."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import json
import affordability_exact as model


def frame(slot):
    i = int(slot[0])
    late = int(slot[-1]=="b")
    pools = {}
    for key,(x,y) in model.POOLS.items():
        s = model.Q//4 if key==model.BRIDGE else model.Q
        pools[key] = dict(ok=True,t0=x,t1=y,d0=9 if x=="WSOL" else 6,
            d1=9 if y=="WSOL" else 6,fee=0,tick=0,spacing=64,sqrt=s,
            liquidity=model.Q,lower=s-s//50,upper=s+s//50,
            usable0=10**12,usable1=10**12)
    return dict(slot=slot,clock=1800000000+10000*i+1020*late,
                bank=800+10*i+late,rent=None,pools=pools)


def test():
    n=0
    def check(v,why):
        nonlocal n
        if not v:
            raise AssertionError(why)
        n+=1
    def refuse(fn,why):
        try:
            fn()
        except model.InvalidEvidence:
            check(True,why)
            return
        raise AssertionError("accepted "+why)
    base,minimum = model.BASE,model.MINIMUM
    fee,cap = model.CHARGE,model.CAP
    hs = model.HYPOTHESES
    q = model.Q
    receipts = {s:frame(s) for s in model.ORDER}
    blank = model.assess({})
    check(blank["released_frames"]==0 and blank["pending_frames"]==16,"pending")
    a,b = receipts["2a"],receipts["2b"]
    check(model._spot(a)==F(125,2),"orientation")
    other=deepcopy(a)
    p=other["pools"][model.BRIDGE]
    p.update(t0="USDC",t1="WSOL",d0=6,d1=9,sqrt=4*q,lower=3*q,upper=5*q)
    model.assess({"2a":other})
    check(model._spot(other)==F(125,2),"inverse orientation")
    same=deepcopy(a)
    p=same["pools"][model.BRIDGE]
    p.update(usable0=1,usable1=1)
    check(model._spot(same)==model._spot(a),"mark independent of quote")
    check(model.assess({"2a":same})["baseline_entries_supported"]==3,"positive tiny vault")
    for key,v in (("usable0",0),("usable1",0),("liquidity",0),("fee",True),
                  ("sqrt",float(1)),("spacing",0),("upper",1<<128),("d0",6)):
        altered=deepcopy(a)
        altered["pools"][model.BRIDGE][key]=v
        refuse(lambda:model.assess({"2a":altered}),"invalid metadata")
    for altered in ({"2b":b},{"2a":b},{"2a":dict(a,bank=True)},
                    {"1a":frame("1a")},{"2a":a,"9b":receipts["9b"]},
                    {"2a":dict(a,rent=0)}):
        refuse(lambda:model.assess(altered),"invalid frame")
    for pair,ok in ((899,False),(900,True),(1020,True),(1112,True),
                    (1140,True),(1141,False)):
        check(model._time(a,dict(b,clock=a["clock"]+pair))==ok,"relative lag")
    check(not model._time(a,dict(b,bank=a["bank"])),"flat bank")
    no = dict(a,clock=None,bank=None,pools={
        k:{"ok":False,"why":"no bank"} for k in model.POOLS})
    check(model.assess({"2a":no,"2b":b})["baseline_sales_supported"]==0,"no retroactive sale")
    for h,maximum in zip(hs,(816935,769904,723662)):
        a0=model._open(F(6129,100),h)
        check(a0["maximum"]==maximum and a0["stake"]==base,"stress maximum")
        for target in (base,minimum):
            d=h+fee
            k=1571826
            for t in (-1,0,1):
                spot=F(1000*((cap-target)*k+t),d*k)
                op=model._open(spot,h)
                expected=target-int(t>0)
                check(op["maximum"]==expected,"threshold signed floor")
                check(op["stake"]==(expected if expected>=minimum else None),"clip")
                charge=spot*d/1000
                check(expected+charge<=cap<expected+1+charge,"one more cannot fit")
    check(model._open(F(1640001,100),0)["maximum"]==-1,"negative floor")
    check(model._open(F(125,2),hs[2])["stake"]==721760,"largest hypothesis")
    check(model._open(F(117),hs[1])["maximum"]==724370,"sale fee excluded")
    check(model._open(F(117),hs[1])["stake"]==base,"never enlarge")
    for exit_spot,goal in zip((6129,6131,6133),(1,0,-1)):
        net=model._cash(dict(principal=base,sale=729792),0,F(6129,100),F(exit_spot,100))
        check(net["net_change"]==goal,"exit revaluation")
    zero=model._cash(dict(principal=base,sale=777871),hs[1],F(125,2),F(125,2))
    check(zero["net_change"]==F(-3,8) and zero["sign"]=="negative","no rounded equality")

    # Both orientations have one unit of guard room at 419999. At 420000
    # each hits equality. Starting sqrt itself remains strictly admissible.
    tight = dict(a["pools"]["JUP-USDC"],fee=1,
                 lower=18446743889241692725,upper=18446744258177414197)
    for src,dst in (("JUP","USDC"),("USDC","JUP")):
        check(model._guard_limit(tight,src)==minimum-1,"guard-only inverse")
        for quantity in (minimum-1,minimum,minimum+1,base):
            out,why=model._leg(tight,src,dst,quantity)
            check((out is not None)==(quantity<minimum),"narrow interval")
            check(why==("PRICED" if quantity<minimum else "END"),"guard reason")
    # Compare the analytical ceiling with independent direct evaluations.
    for f,L,S in product((0,1,2500,999999),(q//2,q,3*q),(q//4,q,2*q)):
        w=S//1000000
        p=dict(tight,fee=f,liquidity=L,sqrt=S,lower=S-w,upper=S+w)
        for src,dst in (("JUP","USDC"),("USDC","JUP")):
            limit=model._guard_limit(p,src)
            check(limit is not None and limit>0,"positive limit")
            check(model._leg(p,src,dst,limit)[1]!="END","at ceiling")
            if limit<2**64-1:
                check(model._leg(p,src,dst,limit+1)[1]=="END","above ceiling")
    restricted=deepcopy(a)
    restricted["pools"]["JUP-USDC"]=tight
    p=restricted["pools"]["PYTH-USDC"]
    p["sqrt"]=p["lower"]+(p["lower"]+10**8-1)//10**8
    c=model.assess({"2a":restricted})
    check(c["direct_endpoint_excludes_minimum"]==1 and c["usable_pool_starts"]==6,
          "two different guard causes")
    check(c["baseline_entries_supported"]==c["baseline_static_supported"]==4
          and c["baseline_exits_due"]==0,"narrow prefix")
    complete=model.assess(receipts)
    check(complete["baseline_sales_supported"]==48,"complete original grid")
    check(all(type(v) is int for v in complete.values()),"coverage projection")
    permit=lambda seal,method,records: seal==model.SEAL and method==model.METHOD
    refuse(lambda:model.closed_report({"2a":a},authorize=permit),"premature valuation")
    refuse(lambda:model.closed_report(receipts,authorize=lambda *args:False),"unauthorized")
    output=model.closed_report(receipts,authorize=permit)
    check(len(output["rows"])==144 and len(output["openings"])==24,"coverage")
    check(len(json.dumps(output))>0,"exact serialization")
    expected={(r["start"],r["route"]):tuple(r["original"]["trade"][k]
              for k in ("buy","immediate","sale")) for r in output["rows"] if r["hypothesis"]==0}
    check(len(expected)==48 and expected[2,"RAY-direct"]==(723661,723660,723660),
          "independent simple fixture")
    check(model.closed_report(receipts,authorize=permit,checked_depth=expected)[
          "baseline_check"]=="48 checked","baseline adapter")
    expected[2,"RAY-direct"]=(723661,723660,723659)
    refuse(lambda:model.closed_report(receipts,authorize=permit,checked_depth=expected),
           "one-atom baseline mismatch")
    loss=deepcopy(receipts)
    loss["2b"]["pools"][model.BRIDGE]=dict(ok=False,why="fixture")
    removed=model.closed_report(loss,authorize=permit)
    check(output["openings"]==removed["openings"],"no lookahead")
    check(model.assess(loss)["baseline_sales_supported"]==45,"three via sales removed")
    for d in hs:
        data=removed["groups"][str(d)]["counts"]
        check(data["sales_priced"]==45 and data["net_priced"]==42
              and data["fee_mark_missing"]==3,"fee mark separate")
    small=deepcopy(receipts)
    small["2b"]["pools"][model.BRIDGE]["usable1"]=1
    masked=model.closed_report(small,authorize=permit)
    check(all(g["counts"]["net_priced"]==45 for g in masked["groups"].values()),
          "one atom vault retains independent reference")
    check(all(g["counts"]["net_priced"]==48 for g in output["groups"].values()),
          "full scenario support")
    return {"mode":"synthetic","checks":n}


if __name__=="__main__":
    print(test())
