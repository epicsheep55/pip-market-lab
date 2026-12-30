"""PIP-194 offline arithmetic oracles. All cent decisions use rational bounds."""
from decimal import Decimal,localcontext
from fractions import Fraction as Q
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

HERE=Path(__file__).resolve().parent
PLAN_SHA="c804798d7e4b31836ed6011aab540c728bdc421fa985729f6ea5b45a05c5be91"
GROWTH_SHA="770911e39377602b9b16392e9bb9e1c252d9f586610476f6a2e4a314a2ef2ea1"
PLANS={"Plan.md":PLAN_SHA,"Growth.md":GROWTH_SHA}
SCALE=10**54
INCOME=(
    ("10000","12000","10"),("10000","8","10"),("10000","12000","4"),
    ("10000","12000","20"),("10000","12000","50"),("10000","12000","60"),
    ("10000","12000","100"),("1","1","0.01"),("1","1000000000","100.00"),
    ("1000000","1","0.01"),("1000000","1000000000","100"),
    ("29","12","0.29"),("23","12000","1.15"),("1","20000","7.33"),
    ("12345","345678","12.34"),("777","50000","99.99"),("999999","10000000","0.03"),
    ("2500","600000","5.00"),("10000","12000","0.01"),("123","901","6.5"),
)
GROWTH=(
    ("10000","4","30","7","1000"),("10000","4","30","7","0"),
    ("10000","4","30","0","1000"),("10000","4","30","-7","1000"),
    ("10000","4","30","0.01","1000"),("10000","4","30","-0.01","1000"),
    ("10000","4","1","10","1000"),("10000","4","80","10","0"),
    ("10000","4","70","20","0"),("10000","4","71","20","0"),
    ("10000","4","80","50","0"),("10000","4","80","-50","0"),
    ("1","100","1","50","0"),("1","100","1","49.99","0"),
    ("1","100","1","-50","1"),("1","100","5","0","0"),
    ("1000000","0.01","1","0","1000000"),("1000000","0.01","80","-50","1000000"),
    ("1000000","0.01","80","50","1000000"),("1000000","100","80","-0.01","0"),
    ("29","0.29","12","1.15","250"),("23","1.15","40","6.5","100"),
    ("1","0.01","17","-17.42","832"),("765432","12.87","79","23.72","1000000"),
    ("10000","4","30","7","2565"),("10000","4","30","7","2566"),
    ("1","25","1","0","3"),("1","25","10","-50","4"),
    ("700","0.37","80","-0.01","0"),("1000000","0.01","80","0","0"),
)


def integer(s,lo,hi):
    if type(s)!=str or not re.fullmatch("[0-9]{1,10}",s) or not lo<=int(s)<=hi:
        raise ValueError("whole USD or horizon out of range")
    return int(s)


def percentage(s,lo,hi):
    if type(s)!=str or not re.fullmatch(r"-?[0-9]{1,3}(?:\.[0-9]{1,2})?",s) or not lo<=Q(s)<=hi:
        raise ValueError("percentage points out of range")
    return Q(s)


def up(x):
    return -(-x.numerator//x.denominator)


def money(amount):
    # Exactly halfway rounds away from zero. All reported totals are nonnegative.
    assert amount>=0
    v=int(amount*100+Q(1,2))
    return f"{v//100}.{v%100:02d}"


def fixed(lo,hi):
    assert 0<=lo<=hi and money(lo)==money(hi),"precision insufficient for cents"
    return money(lo)


def target(m,w):
    amount=up(Q(1200*m,w))
    assert (amount-1)*w<1200*m<=amount*w
    return amount


@lru_cache(maxsize=None)
def root(factor):
    """Bracket the positive monthly multiplier by consecutive 54-decimal rationals."""
    x=factor.numerator*SCALE**12
    d=factor.denominator
    lo,hi=0,SCALE*2
    while lo+1<hi:
        i=(lo+hi)//2
        if i**12*d>x:
            hi=i
        else:
            lo=i
    if lo**12*d==x:
        hi=lo
    assert lo**12*d<=x<=hi**12*d
    return lo,hi


def paid_path(principal,m,annual):
    # Keep balances and cumulative paid as directed integer bounds in 10^-54 dollars.
    lo=hi=principal*SCALE
    paid_lo=paid_hi=0
    want=m*SCALE
    first=None
    partial="0.00"
    for month,year in enumerate([annual[0]]*12+[annual[1]]*12,1):
        a,b=root(Q(year,100))
        available_lo=lo*a//SCALE
        available_hi=(hi*b+SCALE-1)//SCALE
        assert (available_lo<want)==(available_hi<want)
        if first is None and available_hi<want:
            first=month
            partial=fixed(Q(available_lo,SCALE),Q(available_hi,SCALE))
        paid_lo+=min(want,available_lo)
        paid_hi+=min(want,available_hi)
        lo=max(0,available_lo-want)
        hi=max(0,available_hi-want)
    bill=24*want
    return dict(end=fixed(Q(lo,SCALE),Q(hi,SCALE)),paid=fixed(Q(paid_lo,SCALE),Q(paid_hi,SCALE)),
                shortfall=fixed(Q(bill-paid_hi,SCALE),Q(bill-paid_lo,SCALE)),
                full_months=first-1 if first else 24,first_missed=first,partial=partial)


def income(M,B,r):
    m=integer(M,1,10**6)
    bank=integer(B,1,10**9)
    rate=percentage(r,Q(1,100),100)
    capital=target(m,rate)
    return dict(M=M,B=B,r=r,annual=m*12,capital=capital,
                monthly_pct=str(Q(100*m,bank)),annual_pct=str(Q(1200*m,bank)),eight_monthly_pct=str(Q(100*m,8)),
                examples={str(x):target(m,x) for x in (3,4,5,10,20)},
                no_draw_end=money(capital*Q(132*92,10000)),
                up_first=paid_path(capital,m,(132,92)),down_first=paid_path(capital,m,(92,132)))


def growth(M,w,Y,g,C):
    m=integer(M,1,10**6)
    capital=target(m,percentage(w,Q(1,100),100))
    years=integer(Y,1,80)
    annual=1+percentage(g,-50,50)/100
    contribution=integer(C,0,10**6)
    # Split the annuity into exact years and one bounded 12-payment group.
    final=8*annual**years
    years_sum=sum(annual**i for i in range(years))
    factor_bounds=[]
    for limit in root(annual):
        q=Q(limit,SCALE)
        factor_bounds.append(years_sum*sum(q**j for j in range(12)))
    lo,hi=factor_bounds
    gap=max(0,capital-final)
    required=up(gap/hi)
    assert required==up(gap/lo)
    assert final+required*lo>=capital
    assert required==0 or final+(required-1)*hi<capital
    return dict(M=M,w=w,Y=Y,g=g,C=C,capital=capital,
                with_additions=fixed(final+contribution*lo,final+contribution*hi),
                without_additions=money(final),required=required,total_added=contribution*years*12,
                exceeds_input_limit=required>10**6,met=contribution>=required)


def crossing(rate):
    # $8 * q^k >= $3m iff (1+r) ^ k >= ($3m/$8)^12.
    ratio=Q(100+rate,100)
    k=0
    while ratio**k<375000**12:
        k+=1
    assert ratio**(k-1)<375000**12<=ratio**k
    with localcontext() as ctx:
        ctx.prec=40
        duration=Decimal(375000).ln()/(1+Decimal(rate)/100).ln()
    return dict(first_month=k,whole_years=(k+11)//12,years=f"{duration:.8f}")


def generate():
    for name,h in PLANS.items():
        p=HERE.parents[1]/"income_lab"/name
        assert p.resolve()==p and not p.is_symlink() and sha256(p.read_bytes()).hexdigest()==h
    cases=dict(plan=PLAN_SHA,cases=[income(*case) for case in INCOME])
    builds=dict(start=8,goal=3000000,only_eight={str(r):crossing(r) for r in (10,20)},
                cases=[growth(*case) for case in GROWTH])
    return {"Expected.json":cases,"Growth.json":builds}


def encoded(obj):
    return (json.dumps(obj,separators=(",",":"),sort_keys=True,ensure_ascii=True)+"\n").encode("ascii")


def bind(name,raw,save):
    p=HERE/name
    assert p.resolve()==p and not p.is_symlink()
    if save and not p.exists():
        with p.open("xb") as fh:
            fh.write(raw)
    if p.exists():
        assert p.read_bytes()==raw,"conflicting frozen file"
    return sha256(raw).hexdigest()


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S reference.py [--save]")
    for name,data in generate().items():
        print(name,len(data["cases"]),bind(name,encoded(data),bool(sys.argv[1:])))

