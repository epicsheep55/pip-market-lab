"""Public price timing arithmetic. See Timing.md. No I/O."""
from fractions import Fraction
from statistics import median
from itertools import product
from collections import Counter

def require(ok):
    if not ok:
        raise ValueError('inconsistent timing row')

def q(x):
    require(type(x) in (str, int, float, Fraction))
    return Fraction(str(x))

def choose(pool):
    require(len({x['symbol'] for x in pool})==len(pool))
    for r in pool:
        require(type(r['yes']) is int and 10<=r['yes']<=12 and q(r['volume'])>0)
        require(isinstance(r['symbol'],str) and r['symbol'].isalnum())
    return sorted(pool,key=lambda r:(-r['yes'],-q(r['volume']),r['symbol']))

def mark(history,target,side):
    """Input is already restricted to one symbol, quote, team and healthy captures."""
    require(side in ('bid','ask'))
    target=q(target)
    seen={};latest=None;late=False
    ret=dict(status='missing',value=None,at=None,receipt=None,subsequent_dispute=False)
    for receipt,at,price,bid,ask in sorted(history,key=lambda row:q(row[0])):
        delay=q(receipt)-target
        if delay>120:break
        t=q(at)
        if not target<=t<=target+90 or delay<0:continue
        value=(q(price),q(bid),q(ask))
        conflict=(t in seen and value!=seen[t]) or (latest is not None and t<latest)
        if conflict:
            if ret['value'] is None:return ret|dict(status='conflict')
            late=True
        seen[t]=value;latest=t
        if ret['value'] is not None:continue
        if not (0<=q(receipt)-t<=120 and q(price)>0 and 0<q(bid)<q(ask)):continue
        ret.update(status='seen',value=bid if side=='bid' else ask,at=at,receipt=receipt)
    return ret|dict(subsequent_dispute=late)

K=q('.998')
def result(ask,bid,*,cost=True):
    require(q(ask)>0 and q(bid)>0)
    return 100*(q(bid)*(K if cost else 1)/q(ask)-1)

def sign(n):
    return 'positive' if n>0 else 'negative' if n<0 else 'zero'

def values(r):
    bid=r['sale']['value'];a=r['ask'];d=r['delay']['value']
    if bid is None:return None,None
    return result(a,bid),result(d,bid) if d is not None else None

def measure(pick,obs):
    t=q(pick['decision'])
    require(0<=t-q(pick['at'])<=120 and 0<q(pick['bid'])<q(pick['ask']))
    r=pick | dict(delay=mark(obs,t+60,'ask'),sale=mark(obs,t+900,'bid'))
    m=pick['minimum']
    require(m is None or q(m)>0)
    r['size']='unknown' if m is None else ('above' if q(m)>q('.82') else (
        'within_stress' if q(m)<=q('.82')*q('.85')*K else 'initial_only'))
    first,second=values(r)
    bid=r['sale']['value']
    r.update(original=None,delayed=None,difference=None,original_span=None,delayed_span=None)
    if first is not None:
        r['original']=dict(net=float(first),gross=float(result(r['ask'],bid,cost=False)),sign=sign(first))
        r['original_span']=float(q(r['sale']['at'])-q(r['at']))
    if second is not None:
        ask=r['delay']['value']
        r['delayed']=dict(net=float(second),gross=float(result(ask,bid,cost=False)),sign=sign(second))
        r['difference']=float(second-first)
        r['delayed_span']=float(q(r['sale']['at'])-q(r['delay']['at']))
        require(750<=r['delayed_span']<=930)
        require(sign(second-first)==sign(q(r['ask'])-q(ask)))
    return r

def avg(xs):
    return float(sum(xs)/len(xs)) if xs else None

def metric(xs):
    return dict(n=len(xs),mean=avg(xs),positive=sum(x>0 for x in xs),ties=xs.count(0))

def summary(rows):
    pairs=[];original=[];paired=[];counts=Counter()
    for r in rows:
        x,y=values(r)
        if x is not None:original.append(x)
        if y is not None:
            pairs.append((x,y))
            paired.append(r)
            counts[sign(x)+'_to_'+sign(y)]+=1
    x=[a for a,b in pairs];y=[b for a,b in pairs];diff=[b-a for a,b in pairs]
    choices=['negative','zero','positive']
    def limits(group):
        wins=sum(v>0 for v in group)
        return [wins,wins+len(rows)-len(group)]
    return dict(picks=len(rows),matched=len(paired),
        distinct_coins=len({r['base'] for r in rows}),distinct_teams=len({r['team'] for r in rows}),
        paired_coins=len({r['base'] for r in paired}),paired_teams=len({r['team'] for r in paired}),
        first=metric(x),later=metric(y),difference=metric(diff),median=float(median(diff)) if diff else None,
        all_original=metric(original),original_limits=limits(original),delayed_limits=limits(y),
        matrix={k:counts[k] for a,b in product(choices,repeat=2) for k in (a+'_to_'+b,)},
        size={k:sum(r['size']==k for r in rows) for k in ('unknown','above','initial_only','within_stress')},
        disputes=sum(r[k]['subsequent_dispute'] for r in rows for k in ['delay','sale']),
        delay_missing=sum(r['delay']['value'] is None for r in rows),
        sale_missing=sum(r['sale']['value'] is None for r in rows),
        delay_present_sale_missing=sum(r['sale']['value'] is None and r['delay']['value'] is not None for r in rows))

def report(rows):
    require(len({r['slot'] for r in rows})==len(rows))
    return dict(all=summary(rows),halves=[summary([r for r in rows if r['slot']//18==h]) for h in (0,1)],
        excluding={b:summary([r for r in rows if r['base']!=b])['difference']
                   for b in sorted({r['base'] for r in rows})})
