"""Secondary offline timing comparison. Use only the predeclared watch archive."""
from statistics import median,mean
from collections import Counter
import json, math, os, tempfile

from market_snapshot import (ROOT, STATE, require, trusted, checksum, mh, sha, identity, _quote)
from night_watch import BIND, END, COMPARE, signals, snapshot
from agents.proof import recent_sale
from agents.market import ENTRY_READY,entry_signal

CHECK='7d87d68f469d7bc38e908a0cc8c2ae7b511ae8a08589a26cc5b86662a51dda92'
DECL=trusted(ROOT/'night-timing-start.json',CHECK)
START=DECL['start']
UNTIL=DECL['finish']
require(DECL['source']==checksum(ROOT/'Night-timing.md') and DECL['bind']==BIND and
        DECL['registered']<START<END and DECL['end']==END and UNTIL==END+17*60,'Timing protocol')
STORE=ROOT/'night-timing.json'

def age(value):
    if type(value)not in (float,int) or not math.isfinite(value) or value<0:return 'Age unknown'
    return 'Under 24 hours' if value<1440 else '24 hours or more'

def clean(q):
    return bool(0<=q['t']-q['stamp']<=90 and 0<q['price']<math.inf)

def first(xs,start,end):
    return next((q for q in xs if start<=q['stamp']<=q['t']<=end and clean(q)),None)

def measure(a,same):
    t=a['t']
    late=first(same,t+30,t+90)
    finish=first(same,t+900,t+1020)
    if not late or not finish:return None
    delayed=(finish['price']/late['price']-1)*100
    adverse=any(late['t']<=q['stamp']<=q['t']<=finish['t'] and clean(q) and
                q['price']<=late['price']*.85 for q in same)
    return dict(immediate=(finish['price']/a['price']-1)*100,delayed=delayed,
        adverse=adverse,above=None if not a.get('costs') else delayed>a['costs'][2])

def collect(dataset):
    rows=dataset['rows']
    require(sha(rows[:DECL['before']])==DECL['prior'],'Different starting data')
    blacklist={r['pool']for r in signals(rows,COMPARE)if r['t']<START}
    eligible=[r for r in rows if START<=r['t']<END and not r['flag'] and r['checks']
              and r['pool'] not in blacklist and clean(r)]
    if not eligible:return []
    observations={(r['cycle'],sha(r['mint'])):r for r in mh.journal(STATE,START+3600)if START<=r['at']<END}
    picks={}
    for a in eligible:
        if a['pool']in picks:continue
        key=a['cycle'],a['token']
        require(key in observations,'Missing timing record')
        raw=observations[key]
        c=mh.evidence(raw)
        require(raw['at']==a['t'] and raw.get('reference_only')is True and
                sha(identity(c))==a['pool'] and c.price==a['price'] and c.observed_at==a['stamp'],
                'Timing data changed')
        if not recent_sale(c,a['t']):continue
        quotes=_quote(raw,raw['evidence'])
        verified=(quotes=='covered_within_cap' and c.quote_full is True and c.quote_status=='verified'
                  and type(c.impact_pct) in (int,float) and 0<=c.impact_pct<=1)
        chart=entry_signal(c)[0]==ENTRY_READY
        room=bool(a['costs'] and a['costs'][0]=='room')
        mature=rows[-1]['t']>=a['t']+1020
        priced=measure(a,[r for r in rows if r['pool']==a['pool']])if mature else None
        picks[a['pool']]=dict(id=sha(a),age=age(c.age_minutes),chart=chart,quote=verified,room=room,
                              mature=mature,move=priced)
    return list(picks.values())

def validate(data):
    require(data['bind']==CHECK and data['checksum']==sha([data['cases'],data['final']]),'Timing check failed')
    require(len({r['id']for r in data['cases']})==len(data['cases']),'Duplicate timing observation')
    return data

def assess(dataset):
    require(STORE.resolve()==STORE,'Timing output')
    previous=validate(json.loads(STORE.read_bytes())) if STORE.exists() else None
    if previous and previous['final']:return previous['cases']
    cases=collect(dataset)
    if previous:
        for a,b in zip(previous['cases'],cases):
            require(all(a[k]==b[k]for k in ('id','age','chart','quote','room'))
                    and (not a['mature']or a==b),'Invalid timing overlap')
        require(len(previous['cases'])<=len(cases),'Lost a timing observation')
    rows=dataset['rows']
    final=bool((rows and rows[-1]['t']>=UNTIL)or dataset['finished'])
    data=validate(dict(bind=CHECK,cases=cases,final=final,checksum=sha([cases,final])))
    with tempfile.NamedTemporaryFile(mode='wb',dir=ROOT,delete=False)as stream:
        stream.write(json.dumps(data,allow_nan=False).encode('ascii'))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name,STORE)
    require(validate(json.loads(STORE.read_bytes()))==data,'Timing save did not verify')
    return cases

def stats(cases):
    output=[]
    for group in ('Under 24 hours','24 hours or more','Age unknown'):
        subset=[r for r in cases if r['age']==group]
        if not subset and group=='Age unknown':continue
        values=[r['move']for r in subset if r['move'] is not None]
        info=dict(group=group,n=len(subset),closed=sum(r['mature']for r in subset),
                  paired=len(values),above=sum(r['above'] is True for r in values),
                  costs=sum(r['above'] is not None for r in values),dip=sum(r['adverse'] for r in values),
                  joint=sum(r['quote'] and r['chart'] and r['room'] for r in subset))
        for key in ('immediate','delayed'):
            items=[r[key]for r in values]
            info[key]=[f(items) if items else None for f in (mean,median)]
        for key in ('quote','chart','room'):info[key]=sum(r[key] for r in subset)
        output.append(info)
    return output

if __name__=='__main__':
    for value in stats(assess(snapshot())):print(value)
