"""Four non-overlapping periods, selections fixed only by the first snapshot."""
from fractions import Fraction as Q
from statistics import mean
from datetime import datetime,timezone
from math import isfinite
from collections import Counter
FIRST=int(datetime(2026,12,27,19,12,tzinfo=timezone.utc).timestamp())
OFFSETS=(0,0,2400,13200)
TEAMS=tuple('majors networks scaling defi ai infrastructure gaming payments memes'.split())
BAD={'team_error','missing_packet','ambiguous','invalid'}
FEE=(20,0,50)

def need(valid,why='bad evidence'):
    if not valid:
        raise ValueError(why)

def number(x):
    return type(x) in (int,float) and isfinite(x)

def cutoff(i):
    need(type(i) is int and 0<=i<4,'period')
    return FIRST+14400*i

def allowed(i,j):
    need(type(j) is int and 0<=j<4,'stage')
    t=cutoff(i)+OFFSETS[j]
    return (t+900,t+1080) if j else (t-20,t)

def valid_time(i,j,ts):
    a,b=allowed(i,j)
    return number(ts) and a<=ts<=b

def exact(v):
    return Q(str(v))

def percent(ask,bid,bps):
    need(bps in FEE and exact(ask)>0 and exact(bid)>0)
    return 100*(Q(10000-bps,10000)*exact(bid)/exact(ask)-1)

def pick(c,i,team,obj):
    need(team in TEAMS)
    pool,bad=c.candidates(obj,team,cutoff(i))
    if BAD.intersection(bad):
        return 'invalid',None,[],bad
    if i and any(p['at']<=allowed(i-1,3)[1] for p in pool.values()):
        return 'overlap',None,[],bad
    options=sorted((p for p in pool.values() if p['yes']>=10), key=lambda p:(-p['yes'],-exact(p['volume']),p['symbol']))
    via=[(lead,peers) for name,lead,peers in c.choices(i,team,pool) if name=='clearedMean']
    need([a[0] for a in via]==options[:1],'rank')
    if not options:
        return 'empty',None,[],bad
    lead=options[0]
    peers=[x for x in sorted(pool.values(),key=c.order) if x['quote']==lead['quote']]
    need(via[0][1]==peers and lead in peers and lead['passed'] is True,'peer list')
    return 'selected',lead,peers,bad

def bid_at(c,i,j,team,obj):
    need(1<=j<=3)
    return c.candidates(obj,team,cutoff(i)+OFFSETS[j],True)

def price(leader,marks,i,j):
    p=marks.get(leader['symbol'])
    if p is None:
        return None
    need(all(p[k]==leader[k] for k in ('symbol','quote','base','team')),'identity')
    need(valid_time(i,j,p['at']) and p['bid']>0,'sale')
    return dict(at=str(p['at']),bid=str(p['bid']))

def info(lead):
    minimum=lead['min_order']
    return dict(**{k:lead[k] for k in ('symbol','quote','team','base','yes')},
        at=str(lead['at']),ask=str(lead['ask']),volume=str(lead['volume']),
        minimum=None if minimum is None else str(minimum),
        floor='unknown' if minimum is None else 'fits' if exact(minimum)<=Q(82,100) else 'too_high')

def view(c,i,pack,team):
    state,lead,peers,rejections=pick(c,i,team,pack[0])
    z=dict(team=team,state=state,excluded=rejections,choice=None,peers=[],marks=[],reasons=[])
    if not lead:
        return z
    z['choice']=info(lead)
    for j,obj in enumerate(pack[1:],1):
        bids,why=bid_at(c,i,j,team,obj)
        z['marks'].append(price(lead,bids,i,j))
        z['reasons'].append(why)
    for item in peers:
        z['peers'].append(dict(entry=info(item),mark=price(item,bids,i,3)))
    return z

def as_record(c,i,pack):
    need(len(pack)==4,'four readings')
    states=[v['state'] for v in pack]
    keys=[(p['packet']['started'],p['packet']['cycle']) for p in pack if p['state']=='ready']
    method='unavailable' if len(keys)<4 else 'restart' if len({z[0]for z in keys})!=1 else 'repeated' if not all(a[1]<b[1] for a,b in zip(keys,keys[1:])) else 'ready'
    rows=[view(c,i,pack,team)for team in TEAMS]
    selection=[x for x in rows if x['state']=='selected']
    bad=any(r['state'] in ('invalid','overlap')for r in rows)
    if bad:status='invalid'
    elif not selection:status='empty'
    elif method!='ready':status=method
    elif any(None in x['marks'] for x in selection):status='unpriced'
    else:status='matched'
    return dict(i=i,cutoff=cutoff(i),stages=states,sequence=method,rows=rows,status=status,
        clock=[None if p['state']!='ready' else [p['sent'],p['received'],p['packet']['as_of'],p['packet']['cycle']]for p in pack])

def basket(rec,bps):
    if rec['status']!='matched':
        return None
    selected=[x for x in rec['rows'] if x['state']=='selected']
    need(selected and rec['sequence']=='ready')
    def value(t,j):
        return percent(t['choice']['ask'],t['marks'][j]['bid'],bps)
    early,hour,long=[mean(value(t,j) for t in selected) for j in range(3)]
    peer=[]
    for t in selected:
        entries=t['peers']
        if len(entries)>=2 and all(z['mark'] for z in entries):
            peer.append(mean(percent(z['entry']['ask'],z['mark']['bid'],bps) for z in entries))
    relative=long-mean(peer) if len(peer)==len(selected) else None
    return dict(early=early,hour=hour,long=long,gain=long-early,relative=relative)

def test(values):
    seen=[v for v in values if v is not None]
    if any(v<=0 for v in seen):return 'failed'
    return 'met' if len(seen)==4 else 'unresolved'

def describe(records,bps):
    need([z['i'] for z in records]==list(range(len(records))) and 1<=len(records)<=4)
    prices=[basket(r,bps) for r in records]
    vals=[v for v in prices if v is not None]
    timing=test([min(v['gain'],v['long']) if v else None for v in prices])
    ranking=test([v['relative'] if v else None for v in prices])
    def pack(v):return {k:None if a is None else str(a) for k,a in v.items()}
    long=[v['long'] for v in vals]
    def avg(k):
        z=[v[k] for v in vals if v[k] is not None]
        return str(mean(z)) if z else None
    return dict(bps=bps,n=len(vals),timing=timing,ranking=ranking,
        mean={k:avg(k) for k in ('early','hour','long','gain','relative')},
        relative_n=sum(v['relative'] is not None for v in vals),
        less_best=None if len(vals)<2 else str((sum(long)-max(long))/(len(vals)-1)),
        individual=[pack(z) if z else None for z in prices])

def make(records):
    all_picks=[z['choice'] for r in records for z in r['rows'] if z['choice']]
    return dict(scheduled=4,through=len(records),picks=len(all_picks),
        floors=dict(Counter(q['floor'] for q in all_picks)),
        statuses=dict(Counter(z['status'] for z in records)),
        results=[describe(records,k) for k in FEE])
