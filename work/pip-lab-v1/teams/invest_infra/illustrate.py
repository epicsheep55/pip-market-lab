"""PIP-225. Pure hypothetical cost illustrations, no market or account interface."""
from dataclasses import dataclass
from decimal import Decimal as D
from pathlib import Path
import sys, io, csv, hashlib, json

BASE=Path(__file__).resolve().parent
@dataclass(frozen=True)
class Case:
    label:str
    floor:D
    rate:D
    cap:D
    bp:D

def make_case(k,f,r,c,b):
    return Case(k,D(f),D(r),D(c),D(b))
CASES=(
    make_case('Low','.35','.0035','.01',1),
    make_case('Low cap check','.35','.0035','.005',1),
    make_case('Standard','1','.005','.01',5),
    make_case('Stress','1','.005','.01',20),
)
def check(ok):
    if not ok:raise ValueError('comparison failed')
def debit(q,p,c):
    check(type(q) is int and q>=0 and isinstance(p,D) and p.is_finite() and p>0)
    n=p*q
    base=min(c.cap*n,max(c.floor,c.rate*q))
    other=c.bp*n/10000
    return n,base,other,n+base+other
def fit(budget,p,c):
    check(isinstance(budget,D) and budget>=0 and budget.is_finite())
    q=int(budget//p)
    while q and debit(q,p,c)[-1]>budget:q-=1
    n,base,other,total=debit(q,p,c)
    next_debit=debit(q+1,p,c)[-1]
    check(total<=budget<next_debit)
    return q,n,base,other,total,budget-total,next_debit
def encoded(headers,rows):
    s=io.StringIO(newline='')
    w=csv.writer(s,lineterminator='\n')
    w.writerow(headers.split())
    for r in rows:
        w.writerow([format(v,'f') if isinstance(v,D) else v for v in r])
    return s.getvalue().encode('ascii')
def digest(b):return hashlib.sha256(b).hexdigest()
def tables():
    flats=[]
    sizes=[]
    for c in CASES:
        for quantity,unit,orders in [(10,310,1),(10,310,10),(100,1,1),(1000,10,1),(1,40,1)]:
            n,base,other,dr=debit(quantity//orders,D(unit),c)
            n*=orders
            base*=orders
            other*=orders
            dr*=orders
            cr=n-base-other
            check(dr-cr==2*(base+other))
            flats.append([c.label,quantity,unit,orders,n,base,other,dr,cr,cr-dr])
        for amount in ('.62','.80','3100','40000'):
            for p in (100,310,1000):
                sizes.append([c.label,D(amount),p,*fit(D(amount),D(p),c)])
    check(len(flats)==20 and len(sizes)==48)
    fx=D('40000')
    raw=fx*D('.2')/10000
    return {
        'Flat.csv':encoded('case shares unit_usd orders_per_side notional_usd base_per_side allowance_per_side buy_debit sell_credit round_trip_net',flats),
        'Budget.csv':encoded('case debit_limit unit_usd whole_shares notional_usd base_commission allowance debit unspent one_more_debit',sizes),
        'Currency.csv':encoded('method dollars rate_bp calculated_usd minimum_usd cost_usd',[
            ['Retain USD',fx,0,0,0,0],
            ['Manual if eligible',fx,D('.2'),raw,2,max(D('2'),raw)],
            ['Automatic if eligible',fx,3,fx*3/10000,0,fx*3/10000],
        ]),
    }
def exercise():
    for c in CASES:
        check(debit(0,D('310'),c)==(0,0,0,0))
        check(fit(D('3100'),D('310'),c)[0]==9)
        for price in map(D,('.20','1','30','100','310','1000')):
            for qty in (1,3,100,101,199,200,201,1000):
                n,base,other,total=debit(qty,price,c)
                check(0<base<=n*c.cap and 0<other and total>n)
                check(fit(total,price,c)[0]==qty)
                check(fit(total-D('.000001'),price,c)[0]==qty-1)
    for q,p in ((1.2,310),(-1,310),(1,0),(True,100)):
        try:debit(q,D(p),CASES[0])
        except ValueError:continue
        raise ValueError('invalid order admitted')
    check(debit(1,D('40'),CASES[0])[1]==D('.35'))
    check(debit(1,D('40'),CASES[1])[1]==D('.20'))
    check(debit(201,D('310'),CASES[2])[1]==D('1.005'))
    for c,v in zip(CASES,('.66','.66','2.55','7.20')):
        check(debit(10,D(310),c)[-1]==3100+D(v))
def run():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    check(sys.argv[1:] in (['build'],['verify']))
    exercise()
    ns=tables()
    d={k:digest(b)for k,b in ns.items()}
    d.update({k:digest((BASE/k).read_bytes())for k in ('Plan.md','illustrate.py')})
    ns['Receipts.json']=(json.dumps(d,indent=2,sort_keys=True)+'\n').encode('ascii')
    for k,b in ns.items():
        p=BASE/k
        check(p.resolve()==p and p.parent==BASE)
        if sys.argv[1]=='build':
            with p.open('xb')as f:f.write(b)
        check(p.read_bytes()==b)
    print('68 order examples and 3 currency alternatives matched',digest(ns['Receipts.json']))
if __name__=='__main__':run()
