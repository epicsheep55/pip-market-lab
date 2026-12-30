"""No fitting. Prove upper bounds using already settled cash. Exact rational values throughout."""
from pathlib import Path
from fractions import Fraction as Q
from itertools import combinations
from decimal import Decimal,localcontext
from collections import defaultdict,Counter
import hashlib,csv,io,json,sys
assert __debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12)
HERE=Path(__file__).resolve().parent
PRE=HERE.parent
PINS={'Agreement.json':'3181271b92f44e4d6397708c9d88c4ef3ac3e1e2587c0c00ad4bf245f183fd70',
      'affordable/Agreement.json':'cd066df113e49e0ca83a446bb04c6f1569ded1e688869cc6cafcaa34f01a44b1'}
NAMES='BNB BTC ETH SOL TAO XRP ZEC'.split()
TEST=['full']+NAMES
FEES=(0,200,310,3100)
def read(p):
    assert p.resolve()==p and p.is_relative_to(PRE) and p.is_file()
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def get(p):return json.loads(read(p))
def rows(p):return csv.DictReader(io.StringIO(read(p).decode('ascii')),strict=True)
def record(p,b,save):
    if save:
        with p.open('xb')as f:f.write(b)
    assert read(p)==b
    return sha(b)
def pack(data):return (json.dumps(data,sort_keys=True,indent=2,default=str,allow_nan=False)+'\n').encode()
def sources():
    for n,h in PINS.items():assert sha(read(PRE/n))==h
    a=get(PRE/'Agreement.json')
    b=get(PRE/'affordable/Agreement.json')
    assert a['fields']==4200 and b['match'] and b['accounts']==48
    assert sha(read(PRE/'Screen.json'))==a['sha']['Screen.json']
    assert sha(read(PRE/'affordable/Receipt.json'))==b['receipt']
    s=get(PRE/'Screen.json')
    r=get(PRE/'affordable/Receipt.json')
    for d,pin in ((PRE,{'Accounts.csv':s['accounts'],'Sales.csv':s['trades']}),(PRE/'affordable',r['files'])):
        for n,h in pin.items():assert sha(read(d/n))==h
    return dict(pin=PINS,method=sha(read(HERE/'Plan.md')),code=sha(read(Path(__file__).resolve())))
def lists(name):
    for d in (PRE,PRE/'affordable'):
        for r in rows(d/name):
            if d==PRE:
                if r['span']!='all':continue
                name0=r['rule']
            else:
                if r['period']!='later' or r['strategy']=='usual':continue
                name0='additional/'+r['strategy']
            yield int(r['micro']),name0,r
def data():
    counts=Counter()
    by_coin=defaultdict(Counter)
    for fee,n,r in lists('Sales.csv'):
        change=Q(r['net'])
        assert change==Q(r['credit'])-Q(r['debit']) and r['symbol']in NAMES
        counts[fee,n]+=1
        by_coin[fee,n][r['symbol']]+=change
    result={f:{}for f in FEES}
    for fee,n,r in lists('Accounts.csv'):
        assert not int(r['missing']) and not int(r['unresolved'])
        assert counts[fee,n]==int(r['sales'])
        assert n not in result[fee]
        tg=by_coin[fee,n]
        gain=sum(tg.values(),Q(0))
        tests={'full':gain,**{s:gain-tg[s] for s in NAMES}}
        assert 8+gain==Q(r['cash']) and 8+min(tests.values())==Q(r['no_asset'])
        result[fee][n]=tests
    assert all(len(v)==28 and set(v)==set(result[0]) for v in result.values())
    assert len(counts)==112
    return result
def cross(a,b):
    # x*a[0]+(1-x)*a[1] = x*b[0]+(1-x)*b[1]
    z=a[0]-a[1]-b[0]+b[1]
    if z:
        u=(b[1]-a[1])/z
        if 0<u<1:return u
def value(c,x):return c['ZEC']*x+c['SOL']*(1-x)
def upper(tests):
    endpoints={Q(0),Q(1)}
    for a,b in combinations(tests.values(),2):
        u=cross((a['ZEC'],a['SOL']),(b['ZEC'],b['SOL']))
        if u is not None:endpoints.add(u)
    witness=Q(95,100)
    simple=max((value(r,witness),n)for n,r in tests.items())
    bound,w=min((max(value(r,x) for r in tests.values()),x)for x in endpoints)
    active=[n for n,r in tests.items() if value(r,w)==bound]
    assert all(min(r.values())<=value(r,w)<=bound<=simple[0] for r in tests.values())
    return dict(weight_zec=w,upper=bound,at_bound=active,corners=len(endpoints),
                simple=simple[0],highest_at_simple=simple[1],proves_no_positive_average=simple[0]<=0)
def lower(tests):
    best=max((min(a.values()),n,n,Q(1))for n,a in tests.items())
    for (n,a),(m,b) in combinations(tests.items(),2):
        points=set()
        for j,k in combinations(TEST,2):
            w=cross((a[j],b[j]),(a[k],b[k]))
            if w is not None:points.add(w)
        for w in points:
            low=min(w*a[k]+(1-w)*b[k] for k in TEST)
            best=max(best,(low,n,m,w))
    low,n,m,w=best
    assert 0<w<=1
    values={k:w*tests[n][k]+(1-w)*tests[m][k]for k in TEST}
    assert min(values.values())==low
    return dict(lower=low,pair=[n,m],first_weight=w,checks=values)
def decimal(q):
    with localcontext()as c:
        c.prec=32
        return format(Decimal(q.numerator)/Decimal(q.denominator),'.12f')
def run(save):
    assert sources()==get(HERE/'Sealed.json')
    ledgers=data()
    report={}
    plain=io.StringIO(newline='')
    writer=csv.writer(plain,lineterminator='\n')
    writer.writerow(['micro','rule','full_net']+['net_without_'+s for s in NAMES]+['combined_95_5'])
    for fee,tests in ledgers.items():
        result={**upper(tests),**lower(tests)}
        lo,hi=result['lower'],result['upper']
        assert lo<=hi
        result.update(achieved=lo==hi,pretty={k:decimal(v) for k,v in result.items()if isinstance(v,Q)})
        print(fee,decimal(result['simple']),result['highest_at_simple'],decimal(lo),decimal(hi),result['achieved'],decimal(result['weight_zec']),result['pair'])
        report[str(fee)]=result
        for n,r in tests.items():
            writer.writerow([fee,n]+[decimal(r[k]) for k in TEST]+[decimal(value(r,Q(19,20)))])
    meta=dict(seal=sha(read(HERE/'Sealed.json')),count=112,tests=report,
              table=record(HERE/'Checks.csv',plain.getvalue().encode(),save))
    print(record(HERE/'Result.json',pack(meta),save))
if __name__=='__main__':
    task,=sys.argv[1:]
    if task=='seal':print(record(HERE/'Sealed.json',pack(sources()),True))
    elif task in ('save','verify'):run(task=='save')
    else:raise SystemExit('seal, save, verify')
