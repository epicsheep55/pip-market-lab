"""One dated price example per asset, review instant, book and fee. No orders."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'support'))
from decide import *
SOURCES={
 "Sales.csv": "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925",
 "transfer/Sales.csv": "b0b6ecceba31fa2cdeefca60629721338690fbbcb1b4e845b187c2ccb8040f8a",
 "affordable/Sales.csv": "61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0",
 "support/Sales.csv": "e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33",
 "support/Limited-sales.csv": "f55d5b07e067bda0610668583efd95076048abf3d8c3112f9fa70604a9d42e4c",
 "timing/Plan.md": "0ce438f681e54773ee463ee53d1380b43d130ebe432663a5c1f446155995cf8a",
 "score.py": "90a8e6e7f2174b38564d9495a6fe2b51a9adf487994148dc65660ac018dd10db",
 "common.py": "41f2ae06de55af0f5ff49376102437426cd2820545ca740d11728dbd836e6024",
 "support/prepare_v2.py": "ac0430ec94ea318f04bdea26c2572cc363e2c3b3a77bac661a504bea3566002a",
 "support/decide.py": "ca384a5a3ff8db1e5bb5227071878440db2aaa518ca90b2fa4a7ddd6fb54722a"
}
SOLD='entry exit reason units buy sell debit credit net gross'.split()
TICKET=D('0.62')
FEES=(0,200)
def check_sources():
    for rel,h in SOURCES.items():assert hashed(HERE/rel)==h,rel
    assert source_pins()==data(DIR/'Choice-method.json')
    assert hashed(DIR/'Agreement.json')=='07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5'
    assert hashed(DIR/'Receipt.json')==data(DIR/'Agreement.json')['ledger']
    assert data(DIR/'Receipt.json')['files']['Accounts.csv']==hashed(DIR/'Accounts.csv')
    assert v.terms(D(8))==TICKET
    return dict(source=SOURCES,program=hashed(ROOT/'slots.py'),accounts=hashed(DIR/'Accounts.csv'))
def archive(start):
    assert start in PERIODS
    return 'early' if start=='early'else 'later'
def category(symbol):return 'zec'if symbol=='ZEC'else 'other'
def group(t,s):return t[:7],t[11:13],s
def key(r):return archive(r['period']),int(r['micro']),r['decision'],r['symbol']
def norm(r):return tuple(r[f]if i<3 else D(r[f]) for i,f in enumerate(SOLD))
def selected():
    support=defaultdict(list)
    checks={(r['period'],int(r['micro'])):r for r in rows(DIR/'Accounts.csv')
            if r['strategy']=='plurality'and int(r['micro'])in FEES}
    for r in rows(DIR/'Sales.csv'):
        if r['strategy']=='plurality' and int(r['micro'])in FEES:
            support[r['period'],int(r['micro'])].append(r)
    assert len(support)==6 and support.keys()==checks.keys()
    for (p,m),seq in support.items():
        lo,hi=PERIODS[p]
        current=D(8)
        busy=lo-1
        for r in seq:
            t=v.epoch(r['decision'])
            assert lo<=t and t>busy and (t-lo)%(6*v.H)==0 and t+25*v.H<hi
            assert v.terms(current)==TICKET
            current+=D(r['net'])
            assert current==D(r['settled'])
            busy=v.epoch(r['exit'])
        base=checks[p,m]
        assert int(base['sales'])==len(seq) and current==D(base['cash'])
        assert int(base['missing'])==int(base['unresolved'])==0
    return support
def keys_for(accounts):
    keys=Counter()
    for (p,m),seq in accounts.items():
        lo,hi=PERIODS[p]
        days=defaultdict(set)
        for t in range(lo,hi,6*v.H):
            if t+25*v.H<hi:
                s=v.iso(t)
                days[s[:7],s[11:13]].add(s)
        for r in seq:
            dates=days[r['decision'][:7],r['decision'][11:13]]
            assert r['decision'] in dates
            keys.update((archive(p),m,stamp,r['symbol'])for stamp in dates)
    return keys
def existing(desired):
    records={}
    rosters={}
    seen=Counter()
    for name in ('support/Sales.csv','Sales.csv','affordable/Sales.csv','support/Limited-sales.csv','transfer/Sales.csv'):
        counters=Counter()
        for row in rows(HERE/name):
            if int(row['micro'])not in FEES:continue
            if name=='Sales.csv':row['period']={'all':'later','recent':'recent'}[row['span']]
            if name=='transfer/Sales.csv':
                if row['period']!='early':continue
                row.update(units=row['quantity'],sell=row['sale'],settled=row['closed'])
            k=key(row)
            if k not in desired:continue
            before=D(row['settled'])-D(row['net'])
            if v.terms(before)!=TICKET:
                counters['lower_cap']+=1
                continue
            r=norm(row)
            assert r[8]==r[7]-r[6]
            if k in records:assert r==records[k][0],(k,name)
            else:records[k]=r,name
            seen[k]+=1
            counters['seen']+=1
        rosters[name]=dict(counters)
    return records,rosters,seen
def register(save):
    proof=check_sources()
    support=selected()
    needed=keys_for(support)
    cached,flow,seen=existing(needed)
    assert set(cached)<=set(needed)
    for seq in support.values():
        for r in seq:assert cached[key(r)][0]==norm(r)
    out=[dict(venue=p,micro=m,decision=t,symbol=s,needed=n,cached=seen[p,m,t,s])
             for (p,m,t,s),n in sorted(needed.items())]
    record=dict(inputs=proof,selected=sum(map(len,support.values())),requests=needed.total(),unique=len(needed),
        reusable=len(cached),unpriced=len(needed)-len(cached),source_rows=flow,slot_index=keep(ROOT/'Dates.csv',table(out),save))
    print(keep(ROOT/'Calendar.json',pack(record),save),record['selected'],record['requests'],record['unique'],record['reusable'],record['unpriced'],flow)
if __name__=='__main__':
    cmd,=sys.argv[1:]
    assert cmd in ('save','verify')
    register(cmd=='save')
