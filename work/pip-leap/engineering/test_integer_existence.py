"""Exhaustion checks for the synthetic feasibility proof. No market files."""
from fractions import Fraction as F
from itertools import combinations_with_replacement
from math import isqrt

import affordability_exact as calc
from test_affordability_exact import frame
import integer_existence as proof


def test():
    count = 0
    def check(yes,reason):
        nonlocal count
        if not yes:
            raise AssertionError(reason)
        count += 1

    # Independent full enumeration versus interval proof. Keep neither a best
    # witness nor an input recommendation.
    d = 10**80
    for width,expect in ((3,(35,21,19)),(4,(126,84,71))):
        total = exists = extremes = 0
        for y in combinations_with_replacement(range(width+2),width):
            total += 1
            exists += int(any(v>j for j,v in enumerate(y,1)))
            extremes += int(y[0]>1 or y[-1]>width)
            for cost in (F(0),F(d-1,d),F(1),F(d+1,d)):
                for lo in range(1,width+1):
                    for hi in range(lo,width+1):
                        expected = any((y[j-1]-j)*cost.denominator>cost.numerator
                                       for j in range(lo,hi+1))
                        result = proof._any_positive(lambda x:y[x-1],lo,hi,cost)
                        check(result==expected,"enumeration disagreement")
        check((total,exists,extremes)==expect,"independent small oracle")
    for low in range(12):
        for stop in range(low,12):
            def probe(v):
                return (-1 if v-1<low else 0 if v-1<stop else 1),None
            check(proof._partition(probe,1,11)==(low+1,stop+1),"support edges")
    seen=0
    def tight(v):
        nonlocal seen
        seen+=1
        return v+9
    check(not proof._any_positive(tight,420000,723662,F(9)),"ties are not positive")
    check(seen==303663,"no repeated endpoint")
    check(proof._any_positive(lambda x:8,5,6,F(3*d-1,d)),"fraction above zero")
    check(not proof._any_positive(lambda x:8,5,6,F(3)),"plateau tie")
    for v in (True,0.5,"1",None):
        try:
            proof._any_positive(lambda x:8,v,6,F(3))
        except ValueError:
            check(True,"input type")
        else:
            raise AssertionError("accepted non-integer")
    q=calc.Q
    a,b=frame("2a"),frame("2b")
    route="JUP-direct"
    case=proof.synthetic_case
    for r in (route,"JUP-via"):
        full=case(a,b,r,0)
        check(full==dict(status="FULL",domain=303663,excluded=0,
                         supported=303663,unresolved=0,exists=False),"full unchanged")
        check(case(a,None,r,0)["status"]=="UNKNOWN","unpublished endpoint")
        check(case(a,dict(b,bank=a["bank"]),r,0)["status"]=="UNKNOWN","stale bank")
        high=frame("2b")
        high["pools"]["JUP-USDC" if r==route else "JUP-WSOL"].update(
            sqrt=2*q,lower=q,upper=3*q)
        check(case(a,high,r,0)["exists"] is True,"strict positive synthetic")
    small=frame("2a")
    p=small["pools"]["JUP-USDC"]
    p["usable0"]=420003
    result=case(small,b,route,0)
    check(result["status"]=="PARTIAL" and result["supported"]==5
          and result["exists"] is False,"five supported")
    check(case(small,None,route,0)["unresolved"]==5,"excluded entry independent of B")
    p["usable0"]=1
    check(case(small,None,route,0)["status"]=="NO_SUPPORTED_SIZE","known entry exclusion")
    missing=frame("2b")
    missing["pools"][calc.BRIDGE]={"ok":False,"why":"fixture"}
    check(case(a,missing,route,0)["status"]=="UNKNOWN","unverified fee conversion")
    bad=frame("2a")
    bad["pools"][calc.BRIDGE]={"ok":False,"why":"fixture"}
    check(case(bad,b,route,0)["status"]=="UNKNOWN_DOMAIN","unverified first reference")
    bad=frame("2a")
    bad["pools"][calc.BRIDGE].update(sqrt=q,lower=q//2,upper=2*q)
    check(case(bad,b,route,1521825)["status"]=="EMPTY_DOMAIN","below minimum")
    jump=frame("2a")
    jump["pools"]["JUP-USDC"].update(t0="USDC",t1="JUP",sqrt=2*q,
        lower=q,upper=3*q,fee=1,usable1=2)
    target=calc.ROUTES[route]
    j=lambda i:proof._probe(jump,target,i)
    check(j(1)[0]==-1 and j(2)[0]==1 and proof._partition(j,1,2)==(2,2),"skip all OK")
    # Construct synthetic caps with tiny domains. Exhaust every size through
    # the complete independently evaluated trade, including the exact fees.
    for width in (1,3,11):
        small=frame("2a")
        ratio=F(2*(calc.CAP-calc.MINIMUM-width+1)-1,100000)
        # price=1000*ratio, so 50*price equals cap minus target minus half.
        s=isqrt(ratio.numerator*q*q//ratio.denominator)
        small["pools"][calc.BRIDGE].update(sqrt=s,lower=s//2,upper=2*s)
        sa,sb=calc._spot(small),calc._spot(b)
        for r,path in calc.ROUTES.items():
            result=case(small,b,r,0)
            check(result["domain"]==width,"domain length")
            supported=positive=0
            for delta in range(width):
                principal=calc.MINIMUM+delta
                trade=calc._trade(small,b,path,principal)
                if trade["sale"] is not None:
                    supported+=1
                    positive+=int(trade["sale"]-principal > 50*(sa+sb))
            check(result["supported"]==supported and result["exists"]==bool(positive),
                  "full independent sale scan")
    return {"mode":"synthetic","checks":count,"full_enumeration_probes":seen}


if __name__=="__main__":
    print(test())
