"""Cross-check every proposed size and exact rational boundaries, offline."""
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from math import floor, ceil
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
PLAN="e9c7bda8a8b6b5877da17bea5971f45ea0042611ac3460ce528173b6deefeade"
CODE="be45f3fb7791cfebfaa54a30c297d8d4daa8226615906ceae0bddfbf7d99cff7"
if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Requires standalone Python 3.12 -I -S -B")


def pin(name):
    return sha256((HERE/name).read_bytes()).hexdigest()


def save(name,body):
    data=(json.dumps(body,sort_keys=True,indent=2)+"\n").encode("ascii")
    dest=HERE/name
    if dest.exists():
        assert dest.read_bytes()==data, name
    else:
        with dest.open("xb") as h:
            h.write(data)
    print(name,sha256(data).hexdigest())


def scope():
    assert pin("Plan.md")==PLAN and pin("compare.py")==CODE
    return dict(plan=PLAN,calculator=CODE,checker=pin("test_hurdle.py"))


SETUPS={"none":(),"target":(170,),"tracker":(170,90),"bridge":(170,165),"both":(170,165,90)}
M={"marks":Q(1),"bands":Q("1.03")**2,"drift":Q("1.03")**2/Q(".97")}
R=Q("1.007")
USD_PER_LAMPORT=Q(60,10**9)
F=50000*USD_PER_LAMPORT*10**6


def deposit(key):
    return sum((n+128)*2575 for n in SETUPS[key])*USD_PER_LAMPORT*10**6


def percent(q):
    with localcontext() as dc:
        dc.prec=48
        return format((Decimal(q.numerator)/Decimal(q.denominator)-1)*100,".12f")


def oracle(plan,key,r,mode):
    # Solve every inequality for a lower or upper bound in rational micros.
    s=deposit(key)
    bottom=max(420000, floor((Q(".85")*(s+F)+F)/Q(".12"))+1,ceil(2*F/Q(".05")))
    top=min(plan,floor(820000-F-s))
    if bottom>top:
        return "opening"
    excess=r*M[mode]-1
    if excess<=0:
        return "short"
    required=ceil((floor(s+2*F)+1)/excess)
    return "above" if max(bottom,required)<=top else "short"


def enumerate_case(fn,key,mode):
    # A separate forward search. Keep the best result seen up to each proposal.
    # Evaluate the cash conditions directly in nanodollars and treat the chart
    # and per-side conversion terms as independent integer factors.
    rent=sum(60*2575*(n+128) for n in SETUPS[key])
    fee=50000*60
    a,b={"marks":(1007,1000),"bands":(1007*103*103,1000*100*100),
         "drift":(1007*103*103,1000*100*97)}[mode]
    lo=hi=first=None
    unrounded=None
    principal_count=0
    found="opening"
    counts={"opening":0,"short":0,"above":0}
    ties=0
    for p in range(420000,820001):
        debit=p*1000+fee+rent
        gross=p*a//b
        ok=(debit<=820000000 and 97*p*1000>85*debit+100*fee
            and 100*(p*1000-2*fee)>=95*p*1000)
        if ok:
            principal_count+=1
            if lo is None:lo=p
            hi=p
            if found=="opening":found="short"
            if p*a*1000>(debit+fee)*b and unrounded is None:unrounded=p
            if gross*1000==debit+fee:ties+=1
            if gross*1000>debit+fee:
                found="above"
                if first is None:first=p
        observed=fn(p,key,1007,1000,mode)
        assert observed==found,(key,mode,p,observed,found)
        counts[observed]+=1
    s=deposit(key)
    assert rent==s*1000 and fee==F*1000
    open_floor=max(420000, floor((Q(".85")*(s+F)+F)/Q(".12"))+1,ceil(2*F/Q(".05")))
    cap=floor(820000-s-F)
    assert principal_count==max(0,cap-open_floor+1)
    if lo is not None:
        assert lo==open_floor and hi==cap
    threshold=ceil((floor(s+2*F)+1)/(R*M[mode]-1))
    expected_first=max(open_floor,threshold)
    assert first==(expected_first if expected_first<=cap else None)
    ratio=Q(cap+floor(s+2*F)+1,cap)/M[mode] if lo is not None else None
    field=dict(setup=key,mode=mode,deposit_micro=str(s),opening_floor=open_floor,
               cap_micro=cap,eligible_sizes=principal_count,first_above=first,
               first_above_without_final_floor=unrounded,break_even_ties=ties,
               required_principal_for_gain=threshold,counts=counts,
               best_ratio=None if ratio is None else str(ratio),
               chart_percent_at_cap=None if ratio is None else percent(ratio),
               gross_at_cap_micro=None if not lo else floor(cap*R*M[mode]),
               net_at_cap_micro=None if not lo else str(floor(cap*R*M[mode])-cap-s-2*F),
               tier_states={p:fn(p,key,1007,1000,mode) for p in (420000,620000,820000)})
    assert sum(counts.values())==400001
    return field


def boundary_tests(fn,results):
    n=0
    massive=10**2000
    for row in results:
        key,mode=row["setup"],row["mode"]
        s=deposit(key)
        points={420000,620000,820000}
        for k in ("opening_floor","cap_micro","first_above","first_above_without_final_floor"):
            if row[k] is not None:
                points.update(p for p in (row[k]-1,row[k],row[k]+1) if 420000<=p<=820000)
        for p in points:
            upper=min(p,floor(820000-F-s))
            k=floor(s+2*F)+1
            border=Q(upper+k,upper)/M[mode]
            exact_tie=(upper+s+2*F)/upper/M[mode]
            ratios=(R,Q(1),Q(1,2),Q(1,massive),Q(massive),Q(1)/M[mode],exact_tie,
                    border-1/Q(massive),border,border+1/Q(massive),
                    Q(upper+k-1,upper)/M[mode],Q(upper+k+1,upper)/M[mode])
            for r in ratios:
                assert fn(p,key,r.numerator,r.denominator,mode)==oracle(p,key,r,mode)
                n+=1
            if upper>=row["opening_floor"]:
                numer=border.numerator*massive
                denom=border.denominator*massive
                assert fn(p,key,numer-1,denom,mode)=="short"
                assert fn(p,key,numer,denom,mode)=="above"
                assert fn(p,key,numer+1,denom,mode)=="above"
                assert float(Q(numer-1,denom))==float(border)
                assert fn(p,key,exact_tie.numerator,exact_tie.denominator,mode)=="short"
                n+=4
    return n


def synthetic(fn):
    bad=[]
    for i,wrong in enumerate(((419999,820001,620000.0,None,True),("unknown",None,[]),(0,-1,True,None,1007.0),
                              (0,-1,False,None,1000.0),("best",None,{}))):
        for x in wrong:
            args=[620000,"target",1007,1000,"bands"]
            args[i]=x
            try:fn(*args)
            except ValueError:bad.append(i)
            else:raise AssertionError("Invalid input received a verdict")
    # At the strictly required whole gross amount equality passes. At cost
    # equality, or a fraction of a micro above cost, it still fails.
    assert fn(820000,"none",823000,817000,"marks")=="short"
    assert fn(820000,"none",8230009,8170000,"marks")=="short"
    assert fn(820000,"none",823001,817000,"marks")=="above"
    # Exact independent gate tests on synthetic amounts, no change to supplied grids.
    p=Q(620000)
    rent=Q(12,85)*p-Q(185,85)*F
    assert Q(".97")*p==Q(".85")*(p+rent+F)+F
    signs=[Q(".97")*(p+t)>Q(".85")*(p+t+rent+F)+F for t in (-1,0,1)]
    assert signs==[False,False,True]
    equal=40*F
    assert [equal+d>=Q(".95")*(equal+d)+2*F for d in (-1,0,1)]==[False,True,True]
    return dict(invalid_inputs=len(bad),opening_equality_fails=True,return_equality_passes=True,
                gross_equal_cost_fails=True,fractional_surplus_rounds_away=True)


def lot_witness(results):
    # This challenges extrapolation to a discrete token quantity. It is
    # deliberately outside the continuous-quantity classifier.
    case=next(r for r in results if r["setup"]=="target" and r["mode"]=="bands")
    p=case["first_above"]
    cost=p+deposit("target")+2*F
    gross=floor(p*M["bands"]*R)
    atoms=p*103//100
    discrete=floor(atoms*R*Q("1.03"))
    assert gross>cost and discrete<=cost
    # A coarser three-decimal token can reverse the sign as P rises.
    prev=None
    for q in range(p,case["cap_micro"]+1):
        qty=q*103//100000
        net=floor(1000*qty*R*Q("1.03"))-q-deposit("target")-2*F
        if prev is not None and prev>0>=net:
            assert (q-1)*103//100000==qty
            return dict(six_decimal=dict(p=p,continuous_gross=gross,token_atoms=atoms,
                                          discrete_gross=discrete,cost=int(cost)),
                        three_decimal=dict(p1=q-1,p2=q,token_atoms=qty,net1=int(prev),net2=int(net)))
        prev=net
    raise AssertionError("No discrete counterexample found")


def main():
    pins=scope()
    fn=runpy.run_path(str(HERE/"compare.py"))["classify"]
    if sys.argv[1:]==["--seal"]:
        save("Seal.json",pins)
        return
    assert json.loads((HERE/"Seal.json").read_text("ascii"))==pins
    controls=synthetic(fn)
    rows=[enumerate_case(fn,s,m) for s,m in product(SETUPS,M)]
    tests=boundary_tests(fn,rows)
    witness=lot_witness(rows)
    assert scope()==pins
    output=dict(seal=pin("Seal.json"),rows=rows,proposal_verdicts=400001*len(rows),
                independent_ratio_checks=tests,synthetic=controls,lot_counterexamples=witness)
    save("Proof.json",output)
    print("proposal verdicts",output["proposal_verdicts"],"ratios",tests,"witness",witness)
    for r in rows:
        print(*(r[k] for k in ("setup","mode","opening_floor","cap_micro","first_above","first_above_without_final_floor",
                               "required_principal_for_gain","net_at_cap_micro","chart_percent_at_cap","counts")))


if __name__=="__main__":
    main()
