"""Secondary audit by exact rational USD economics, independent of primary code."""
from collections import defaultdict
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
import json
from math import floor, gcd
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/"solana_range"/"Results.json"
ARCHIVE="54b7c14e6bf7afed0f566154ab27d2aeb305a3ce23ed2c36d2f6d542aeb2f2b3"
U=10**11
MIC=10**6
P=Q("0.62")
F=Q("0.0030645")
D=Q("0.04624177275")
RULES=("recovery","continuation")
PERIODS=("continuous","first","second")
RATES={"standard":Q(199,200),"stress":Q(197,200)}
SYMBOLS={"JUPUSDT","PYTHUSDT","RAYUSDT"}


def tick(x):
    assert (x*U).denominator==1
    return int(x*U)


def exact_sum_floor(ratios):
    # Accumulate integral units and residual numerator/denominator independently.
    whole,n,d=0,0,1
    for x in ratios:
        i,f=divmod(x.numerator,x.denominator)
        whole+=i
        den=x.denominator
        k=gcd(d,den)
        n=n*(den//k)+f*(d//k)
        d*=den//k
        carried,n=divmod(n,d)
        whole+=carried
    return whole


def pair(buy,sell,factor):
    theoretical=P*MIC*sell/buy
    received=theoretical*factor**2
    return theoretical,received


def detail(t,case,first):
    factor=RATES[case]
    amount=P+F+(D if first else 0)
    assert t["debit"]==tick(amount) and t["deposit"]==tick(amount-P-F)
    if t["reason"] in ("held_missing","exit_missing"):
        assert all(t[field] is None for field in ("gross","net","exit","duration","exit_price"))
        return None
    assert t["reason"] in ("time","stop")
    assert t["entry_price"]>0 and t["exit_price"]>0
    a,h=pair(t["entry_price"],t["exit_price"],factor)
    raw=Q(floor(a),MIC)
    gross=Q(floor(h),MIC)
    result=gross-F-amount
    assert tick(gross)==t["gross"] and tick(result)==t["net"]
    assert tick(raw-P)-tick(raw-gross)-tick(2*F)-t["deposit"]==t["net"]
    if t["reason"]=="stop":
        assert gross-F<=Q(85,100)*amount
    else:
        assert t["duration"]==48
    return a,h


def audit_subset(pairs,rate):
    aa=[a for _,a,h in pairs]
    hh=[h for _,a,h in pairs]
    sales=sum(floor(h) for h in hh)
    ideal=sum(floor(a) for a in aa)
    costs=sum(t["deposit"] for t,a,h in pairs)
    n=len(pairs)
    valuation=dict(count=n,price=(ideal-620000*n)*100000,conversion=(ideal-sales)*100000,
                   fees=tick(2*F*n),deposits=costs,net=sum(t["net"] for t,a,h in pairs),
                   gross=sales*100000,principal=tick(P*n),hours=sum(t["duration"] for t,a,h in pairs))
    assert valuation["net"]==valuation["price"]-valuation["conversion"]-valuation["fees"]-costs
    too_early=sum(floor(floor(a)*rate**2) for a in aa)
    floor_a=exact_sum_floor(aa)
    floor_h=exact_sum_floor(hh)
    delta=[a-h for _,a,h in pairs]
    rounding=dict(raw_sum_floor=floor_a,gross_sum_floor=floor_h,
                  raw_gap=floor_a-ideal,gross_gap=floor_h-sales,
                  actual_drag=ideal-sales,drag_account_floors=floor_a-floor_h,
                  drag_sum_floor=exact_sum_floor(delta),drag_floor_sum=sum(floor(x) for x in delta),
                  double_floor_gross=too_early,double_floor_shortfall=sales-too_early)
    return valuation,rounding


def audit(record,case,claim):
    names=set()
    pairs=[]
    pending=0
    for t in record["trades"]:
        assert t["symbol"] in SYMBOLS and not pending
        row=detail(t,case,t["symbol"] not in names)
        names.add(t["symbol"])
        if row is None:
            pending=t["debit"]
        else:
            pairs.append((t,*row))
    total,rounding=audit_subset(pairs,RATES[case])
    expected=dict(all_sales=total,rounding_micro=rounding)
    for label in ("time","stop"):
        by_reason=[item for item in pairs if item[0]["reason"]==label]
        expected[label]=audit_subset(by_reason,RATES[case])[0]
    for k,v in expected.items():
        assert claim[k]==v,k
    assert claim["unmatched_debit"]==pending
    assert len(pairs)==record["sold"] and record["bought"]==len(pairs)+int(bool(pending))
    assert len(names)*tick(D)==record["deposits"]
    assert total["fees"]+tick(F)*int(bool(pending))==record["fees"]
    assert record["principal"]==tick(P*record["bought"]) and record["sales"]==total["gross"]
    assert record["cash"]==8*U+total["net"]-pending
    assert record["stops"]==expected["stop"]["count"]
    assert record["status"]==("unresolved" if pending else "resolved")
    assert record["net"]==(None if pending else total["net"])
    assert record["closing"]==(None if pending else record["cash"])
    assert record["wins"]==sum(t["net"]>0 for t,a,h in pairs)
    assert total["hours"]==record["duration_hours"]
    return len(pairs)


def controls():
    factor=Q(199,200)
    a,h=pair(1,1,factor)
    assert a==620000 and h==Q(1227631,2)
    assert floor(a)-floor(h)==6185 and floor(a-h)==6184
    assert exact_sum_floor([h,h])-2*floor(h)==1
    assert exact_sum_floor([Q(2,3),Q(2,3)])==1
    assert floor(pair(4,5,factor)[0])>620000>floor(pair(4,3,factor)[0])
    price=Q(86,100)
    low=Q(floor(pair(1,price,factor)[1]),MIC)
    assert low>Q(".85")*P and low-F<=Q(".85")*(P+F)
    ordinary=P+F+D
    assert 10*(P+D)<10*ordinary and 10*(P+F)<10*(P+D)
    t=dict(entry_price=1,exit_price=1,debit=tick(ordinary),deposit=tick(D),reason="time",
           gross=floor(h)*100000,net=floor(h)*100000-tick(F+ordinary),duration=48,exit=1)
    assert detail(t,"standard",True)==(a,h)
    repeat=dict(t,debit=tick(P+F),deposit=0,net=t["net"]+tick(D))
    detail(repeat,"standard",False)
    invalid=[dict(t,gross=t["gross"]+1),dict(t,net=t["net"]+1),dict(t,deposit=0),
             dict(t,reason="stop"),dict(t,duration=47)]
    for wrong in invalid:
        try:
            detail(wrong,"standard",True)
        except AssertionError:
            pass
        else:
            raise AssertionError("undetected mutation")
    missing=dict(t,reason="exit_missing",exit=None,exit_price=None,gross=None,net=None,duration=None)
    assert detail(missing,"standard",True) is None
    print("Independent synthetic checks passed")


def compare():
    archive=SOURCE.read_bytes()
    assert sha256(archive).hexdigest()==ARCHIVE
    results=json.loads(archive)["accounts"]
    proof=(HERE/"Attribution.json").read_bytes()
    claims=json.loads(proof)["accounts"]
    assert len(claims)==12
    counts={}
    for period,signal,case in product(PERIODS,RULES,RATES):
        key="/".join((period,case,signal,"all"))
        counts[key]=audit(results[key],case,claims[key])
    assert SOURCE.read_bytes()==archive
    body=dict(archive=ARCHIVE,results=sha256(proof).hexdigest(),checker=sha256(Path(__file__).read_bytes()).hexdigest(),
              accounts=len(counts),sales_checked=counts)
    output=(json.dumps(body,indent=2,sort_keys=True)+"\n").encode("ascii")
    target=HERE/"Independent.json"
    if target.exists():
        assert target.read_bytes()==output
    else:
        with target.open("xb") as stream:stream.write(output)
    print("Independent reconciliation passed",len(counts),sha256(output).hexdigest())


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit("Requires isolated Python 3.12 -I -B -S")
    controls()
    if sys.argv[1:]==["--compare"]:compare()
