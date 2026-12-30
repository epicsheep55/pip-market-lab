"""Fixed rules for a single continuation date. All returns below use percentage points."""
from fractions import Fraction as Q
from statistics import mean,median
import re,math

RATES=(20,0,50)
KEYS=('screen','pilot')
DAY=86400
def need(t,m='unverified reading'):
    if not t:raise ValueError(m)
def numeric(v):
    return type(v)in (float,int)and math.isfinite(v)
def valid(q):
    return type(q)is dict and set(q)=={'at','bid','ask'}and all(numeric(i)and i>0 for i in q.values())and q['bid']<q['ask']
def valid_exit(q,t,done):
    return numeric(t) and numeric(done)and valid(q)and t<=q['at']<=done<=t+180 and done-q['at']<=120
def exact(q,k):
    need(valid(q))
    return Q(str(q[k]))
def mid(q):return (exact(q,'ask')+exact(q,'bid'))/2
def spread(q):return (exact(q,'ask')-exact(q,'bid'))/mid(q)
def movement(r):return 100*(mid(r['start'])/mid(r['previous'])-1)
def high(r):return movement(r)>=Q(7,10)
def result(start,later,cost=20):
    need(type(cost)is int and cost in RATES)
    return 100*(exact(later,'bid')*Q(10000-cost,10000)/exact(start,'ask')-1)
def matching(universe):
    need(len({r['symbol'] for r in universe})==len(universe))
    leads=sorted((a for a in universe if high(a)),key=lambda k:k['symbol'])
    remain=[a for a in universe if not high(a)]
    pairs={}
    for a in leads:
        choices=[r for r in remain if (r['team'],r['quote'])==(a['team'],a['quote'])]
        if not choices:continue
        b=min(choices,key=lambda r:(abs(spread(a['start'])-spread(r['start'])),r['symbol']))
        remain.remove(b);pairs[a['symbol']]=b['symbol']
    return pairs
def eligible(group,r):
    need(group in KEYS)
    need(type(r)is dict and set(r)=={'symbol','base','team','quote','minimum','previous','start'})
    symbol=r['symbol']
    need(r['quote']in ('USDT','USDC')and re.fullmatch('[A-Z0-9]{1,30}',r['base'])and symbol==r['base']+r['quote'])
    need(re.fullmatch('[a-z_]{2,30}',r['team'])and numeric(r['minimum'])and r['minimum']>.82)
    need(valid(r['previous'])and valid(r['start'])and DAY<=r['start']['at']-r['previous']['at']<=DAY+300)
    return True
def validate(univ):
    need(set(univ)==set(KEYS))
    for group in KEYS:
        item=univ[group];rows=item['rows']
        need(set(item)=={'opening','rows'}and numeric(item['opening']))
        need(len(rows)==(326 if group=='screen'else 8)and len({r['base']for r in rows})==len(rows))
        need(all(eligible(group,r)and 0<=item['opening']-r['start']['at']<=120 for r in rows))
    need({'TAOUSDT','ZECUSDT'}<=set(r['symbol']for r in univ['screen']['rows']))
    need(set(r['base']for r in univ['pilot']['rows'])=={'ETH','BTC','BNB','ENA','UNI','TAO','BEAMX','ZEC'})
def fmt(x):
    if x is None:return None
    need(isinstance(x,Q))
    return str(x)
def stats(v):
    return dict(n=len(v),positive=sum(x>0 for x in v),flat=sum(x==0 for x in v),mean=fmt(mean(v))if v else None,
           median=fmt(median(v))if v else None,trim=fmt((sum(v)-max(v))/(len(v)-1))if len(v)>1 else None)
def report(book,ends):
    validate(book);need(set(ends)==set(KEYS))
    for g in KEYS:
        t=book[g]['opening']+DAY
        need(set(ends[g])<={r['symbol']for r in book[g]['rows']})
        need(all(valid(q)and t<=q['at']<=t+180 for q in ends[g].values()))
    index={r['symbol']:r for r in book['screen']['rows']}
    links=matching(index.values())
    later=ends['screen']
    pairs=[(a,b) for a,b in links.items()if a in later and b in later]
    rates=[]
    for fee in RATES:
        scores={s:result(index[s]['start'],q,fee)for s,q in later.items()}
        same=[scores[a]-scores[b]for a,b in pairs]
        cats={}
        for (a,_),value in zip(pairs,same):
            cats.setdefault(index[a]['team'],[]).append(value)
        by=[mean(z)for z in cats.values()]
        rates.append(dict(bps=fee,leads=stats([scores[a]for a,b in pairs]),controls=stats([scores[b]for a,b in pairs]),
                delta=stats(same),equal=fmt(mean(by)) if by else None,categories={k:stats(v)for k,v in sorted(cats.items())},
                high=stats([v for k,v in scores.items()if high(index[k])]),
                low=stats([v for k,v in scores.items()if not high(index[k])])))
    pilot=[];series={s:[]for s in ('first','hold','fresh','change')}
    for r in sorted(book['pilot']['rows'],key=lambda k:k['symbol']):
        a=r['symbol'];p=r['previous'];q=r['start'];last=ends['pilot'].get(a)
        one=result(p,q)
        hold=result(p,last)if last else None;next_day=result(q,last)if last else None
        detail=dict(first=one,hold=hold,fresh=next_day,change=hold-one if last else None)
        if last:
            for k in detail:series[k].append(detail[k])
        pilot.append(dict(symbol=a,values={k:fmt(v)for k,v in detail.items()}))
    return dict(planned=len(index),higher=sum(high(r)for r in index.values()),links=links,paired=len(pairs),priced=len(later),
                rates=rates,pilot=pilot,holding={k:stats(v)for k,v in series.items()})
