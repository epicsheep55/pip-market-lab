"""Illustrative matched-account reconciliation, not a new route selector.

Pure arithmetic on synthetic records with valid matching clocks only. It never
loads market data, makes a decision, or repairs an unsupported observation.
"""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product
from collections import Counter


@dataclass(frozen=True)
class Choice:
    status:str               # unsupported, cash, missing, priced
    arm:int|None             # route selected using opening data only
    lot:int|None             # whole token lot bought on selected route
    gross:int|None           # proceeds from entire lot when observed
    deposit:int|None         # actual illustrative lamports held aside


def integer(x,lo=1):
    return type(x)is int and x>=lo


def verify(c):
    if c.status=="unsupported":
        return (c.arm,c.lot,c.gross,c.deposit)==(None,None,None,None)
    if not integer(c.arm,0) or c.arm>1 or not integer(c.lot) or not integer(c.deposit,0):
        return False
    if c.status=="priced":
        return integer(c.gross)
    return c.status in ("cash","missing")and c.gross is None


def component(c,p,q0,q1):
    if c.status in ("missing","unsupported"):
        return None
    if c.status=="cash":
        return (F(0),)*4
    # Purchase principal is USDC. All fees and opening deposits are
    # translated from lamports to micro-USDC at the corresponding SOL mark.
    return (F(c.gross),-F(p),-F(c.deposit)*q0/1000,-50*(q0+q1))


def compare(quantity,cashback,p,q0,q1):
    a,b=quantity,cashback
    if not (verify(a)and verify(b)):
        raise ValueError("bad simulated document")
    if not integer(p) or not all(type(x)is F and x>0 for x in (q0,q1)):
        raise ValueError("units")
    if (a.status=="unsupported")!=(b.status=="unsupported"):
        raise ValueError("required joint opening support")
    if a.arm==b.arm and a!=b:
        raise ValueError("same choice with inconsistent accounting")
    x,y=component(a,p,q0,q1),component(b,p,q0,q1)
    if x is None or y is None:
        return dict(state="unsupported" if a.status=="unsupported" else "missing",
                    gap=None,contributions=None)
    diff=tuple(j-i for i,j in zip(x,y))
    gap=sum(diff,F())
    if a.status==b.status=="cash":
        state="both_idle"
    elif a.status=="cash" or b.status=="cash":
        state="one_idle"
    elif a.arm==b.arm:
        state="same_active"
    else:
        state="changed_active"
        assert diff[1]==diff[3]==0
        assert gap==b.gross-a.gross-(b.deposit-a.deposit)*q0/1000
    return dict(state=state,gap=gap,contributions=diff)


def summarize(paired):
    # Keep a separate schedule for each ticket and account scenario.
    required=set(product(range(4,10),("JUP","RAY","PYTH")))
    gaps=[]
    by_state=Counter()
    contributions=[F(0)]*4
    for key,a,b,p,q0,q1 in paired:
        if key not in required:
            raise ValueError("duplicate or unexpected start")
        required.remove(key)
        out=compare(a,b,p,q0,q1)
        by_state[out["state"]]+=1
        if out["gap"]is None:
            continue
        gaps.append(out["gap"])
        contributions=[j+i for j,i in zip(contributions,out["contributions"])]
    if required:
        raise ValueError("incomplete schedule")
    n=len(gaps)
    total=sum(gaps,F())
    assert sum(contributions)==total
    return dict(counts=by_state,comparable=n,scheduled=18,
                sum_on_comparable=total if n else None,
                accounting=contributions if n else None,
                mean=total/n if n else None,
                mean_omit_one_largest=(total-max(gaps))/(n-1)if n>1 else None)


def run():
    # Standalone synthetic fixture. No actual 4–9 input is accessed.
    q0,q1=F(59),F(60)
    price=723662
    direct=Choice("priced",0,1000200,780000,754475)
    bridge=Choice("priced",1,1000500,781000,1508950)
    missing=Choice("missing",1,1000500,None,1508950)
    both=Choice("unsupported",None,None,None,None)
    idle0=Choice("cash",0,1000200,None,754475)
    idle1=Choice("cash",1,1000500,None,1508950)
    c=lambda a,b:compare(a,b,price,q0,q1)
    z=c(bridge,direct)
    assert z["state"]=="changed_active" and z["gap"]==F("43514.025")
    assert z["contributions"]==(-1000,0,F("44514.025"),0)
    assert c(idle1,idle0)["gap"]==c(direct,direct)["gap"]==0
    assert c(idle1,direct)["gap"]==F("5873.975")
    assert c(bridge,idle0)["gap"]==F("37640.05")
    assert c(missing,missing)["gap"]is c(missing,idle0)["gap"]is None
    assert c(both,both)["gap"]is None
    mismatch=Choice("priced",0,1000200,780001,754475)
    for x,y in ((both,direct),(mismatch,direct),(idle0,direct),(bridge,missing)):
        try:
            c(x,y)
        except ValueError:
            continue
        raise AssertionError("inconsistent accounting")
    sequence=[(bridge,direct),(direct,bridge),(direct,direct),
              (idle1,idle0),(both,both),(idle1,direct),(missing,direct),
              (bridge,idle0),(missing,missing)]
    rows=[(k,a,b,price,q0,q1) for k,(a,b)in
          zip(product(range(4,10),("JUP","RAY","PYTH")),sequence*2)]
    z=summarize(rows)
    assert z==summarize(rows[::-1])
    assert z["comparable"]==12
    assert z["counts"]==dict(changed_active=4,same_active=2,both_idle=2,
                              one_idle=4,unsupported=2,missing=4)
    assert z["sum_on_comparable"]==F("87028.05")
    assert z["mean_omit_one_largest"]==F("43514.025")/11
    for bad in [rows[:17],rows+[rows[-1]],rows[:17]+[rows[0]]]:
        try:
            summarize(bad)
        except ValueError:
            continue
        raise AssertionError("omission or duplicate")
    for n in (0,1):
        rare=[(r[0],direct,direct,price,q0,q1) if i<n
              else (r[0],both,both,price,q0,q1) for i,r in enumerate(rows)]
        test=summarize(rare)
        assert test["comparable"]==n and test["mean_omit_one_largest"]is None
    return z


if __name__=="__main__":
    import json
    print(json.dumps(run(),default=str))
