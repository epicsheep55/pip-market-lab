"""Time Machine price comparison on a fixed set of public starting decisions."""
from fractions import Fraction as Q
from datetime import datetime,timezone
from math import isfinite
from collections import Counter

START=int(datetime(2026,12,27,19,12,tzinfo=timezone.utc).timestamp())
TEAMS=tuple('majors networks scaling defi ai infrastructure gaming payments memes'.split())
ROLES=tuple('MARKET_RISK LIQUIDITY_DATA TURNOVER ACTIVITY DIRECTION RANGE_POSITION VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M'.split())
COSTS=(20,0,50)
TICKET=Q(82,100)
DURATIONS=(16,12,8,4)
END=START+16*3600
def ok(cond,msg='Invalid comparison'):
    if not cond:raise ValueError(msg)
def time_ok(x):return type(x)in(int,float)and isfinite(x)
def positive(v):return None if v is None else v>0
def status(checks):
    if any(x is False for x in checks):return 'failed'
    return 'met' if all(x is True for x in checks)else 'unknown'
def mean(z):return sum(z,Q(0))/len(z)if z and None not in z else None
def dec(r):
    if type(r)is Q:
        v=round(float(r),10)
        ok(isfinite(v))
        return v or (float(r)if r else 0.0)
    if type(r)is dict:return {k:dec(v) for k,v in r.items()}
    if type(r)in (list,tuple):return [dec(v)for v in r]
    return r
def money(x):
    ok(type(x)is str and 0<len(x)<42 and x==x.strip()and all(c in 'eE.0123456789-+'for c in x))
    v=float(x)
    ok(0<v<1e31 and isfinite(v)and str(v)==x or x.isdigit()and str(int(x))==x and 0<int(x)<10**31)
    q=Q(x)
    ok(q>0)
    return q
def schedule(i):
    ok(type(i)is int and 0<=i<4)
    at=START+14400*i
    return ((at-20,at),(at+900,at+1080),(END-300,END-120))
def price_valid(row,k,i):
    at=row['at'];until=row['valid_until']
    lo,hi=schedule(i)[k]
    ok(time_ok(at)and time_ok(until)and at<=until<=at+120.00001)
    if k==0:ok(at<=hi<=until and hi-at<=120 and (i==0 or at>hi-120))
    else:ok(lo<=at<=hi)
def eligible(row,i):
    price_valid(row,0,i)
    s=row['symbol'];quote=row['quote'];base=row['base']
    ok(type(s)is str and type(base)is str and 1<=len(base)<=32 and base.isalnum()and
        base==base.upper() and quote in ('USDT','USDC') and base!=quote and s==base+quote and row['team']in TEAMS)
    ok(money(row['ask'])>money(row['bid']) and money(row['volume'])>0)
    if row['minimum']is not None:money(row['minimum'])
    votes=row['votes']
    ok(set(votes)==set(ROLES) and all(v in ('YES','NO')for v in votes.values()))
    ok(all(votes[a]=='YES'for a in ROLES[:2]))
    yes=sum(v=='YES' for v in votes.values())
    ok(type(row['yes'])is int and row['yes']==yes and row['passed'] is (yes>=10))
def timing(row):
    v=row['votes']
    return sum(v[k]=='YES' for k in ROLES[-2:])
def ratio(a,b):
    left,right=money(a['volume']),money(b['volume'])
    return max(left/right,right/left)
def rank(r):return (-r['yes'],-money(r['volume']),r['symbol'])
def selection(entries,i):
    seen=set()
    for r in entries:
        eligible(r,i)
        ok(r['base']not in seen,'Repeated base');seen.add(r['base'])
    passed=sorted((r for r in entries if r['passed']),key=rank)
    leaders={}
    for row in passed:leaders.setdefault(row['team'],row)
    picks=[]
    for a in list(leaders.values())[:3]:
        controls=[r for r in entries if r['team']==a['team']and r['quote']==a['quote']and r['yes']<10]
        peer=min(controls,key=lambda b:(ratio(a,b),-b['yes'],b['symbol']),default=None)
        picks.append((a,peer))
    return picks,dict(cleared=len(entries),passed=len(passed),categories=len(leaders),double_no=sum(timing(x)==0 for x in passed),
                      choices=len(picks),selected_double_no=sum(timing(x)==0 for x,_ in picks))
def minimum(a):
    if a['minimum']is None:return 'unknown'
    return 'fits'if money(a['minimum'])<=TICKET else 'over'
def percent(ask,bid,bps):
    ok(type(bps)is int and bps in COSTS)
    return 100*(money(bid)/money(ask)*Q(10000-bps,10000)-1)
def leg(a,marks,clocks,i):
    result=[]
    for k,m in enumerate(marks,1):
        p=m.get(a['symbol'])
        if not p:result.append(None);continue
        ok(all(p[x]==a[x]for x in ('team','base','quote','symbol')))
        price_valid(p,k,i)
        ok(money(p['ask'])>money(p['bid']) and clocks[k]is not None)
        current=p['at'];stamp=clocks[k]['received']
        ok(current<=clocks[k]['asof']<=stamp<=p['valid_until'] and stamp-current<=120)
        result.append(p)
    return dict(symbol=a['symbol'],team=a['team'],price=a['ask'],minimum=a['minimum'],gate=minimum(a),yes=a['yes'],
        negatives=[k for k in ROLES if a['votes'][k]=='NO'],short=timing(a),at=a['at'],
        early=result[0],late=result[1])
def changes(pair,bps):
    q=pair['choice'];peer=pair['peer']
    def calc(a,t):return percent(a['price'],a[t]['bid'],bps)if a and a[t]else None
    def sub(a,b):return a-b if None not in (a,b)else None
    x,y=calc(q,'early'),calc(q,'late')
    u,v=calc(peer,'early'),calc(peer,'late')
    return dict(early=x,late=y,added=sub(y,x),peer_early=u,peer_late=v,peer_added=sub(v,u),
                late_gap=sub(y,v),increment=sub(sub(y,x),sub(v,u)))
def clock(clocks,i):
    ok(type(clocks)is list and len(clocks)==3)
    for t,(a,b)in zip(clocks,schedule(i)):
        if t is None:continue
        ok(set(t)=={'started','cycle','asof','sent','received'})
        ok(all(time_ok(v)for v in t.values())and type(t['cycle'])is int and t['cycle']>0)
        ok(a<=t['sent']<=t['received']<=b and t['received']-t['sent']<8)
        ok(0<t['started']<=t['asof']<=t['received'] and t['received']-t['asof']<=120)
    valid=[t for t in clocks if t is not None]
    if len({r['started']for r in valid})>1:return 'restart'
    if not all(a['cycle']<b['cycle'] and a['asof']<b['asof'] for a,b in zip(valid,valid[1:])):return 'sequence'
    return 'missing'if len(valid)<3 else 'verified'

def accounting(pairs,bps,ready,entry):
    observed=[changes(p,bps)for p in pairs]
    fits=[r for r,p in zip(observed,pairs)if p['choice']['gate']=='fits']
    def joint(z):
        return all(r['early']is not None and r['late']is not None for r in z)
    full=bool(ready and observed and joint(observed))
    matched=bool(full and all(r['peer_early']is not None and r['peer_late']is not None for r in observed))
    def take(k):
        if not (full if k in ('early','late','added') else matched):return None
        return mean([row[k] for row in observed])
    def cents(rows,at):
        if not entry or rows and not (ready and joint(rows)):return None
        return TICKET*sum((r[at]for r in rows),Q())
    less=mean(sorted(r['late']for r in observed)[:-1]) if full else None
    return dict(bps=bps,paired=full,matched=matched,early=take('early'),late=take('late'),extra=take('added'),
        peer_early=take('peer_early'),peer_late=take('peer_late'),peer_extra=take('peer_added'),
        advantage=take('late_gap'),increment=take('increment'),less_best=less,rows=observed,
        paper=[cents(observed,k)for k in ['early','late']],limited=[cents(fits,k)for k in ['early','late']])
def assess(x,i):
    clocks=x['clocks']
    rhythm=clock(clocks,i)
    ok(x['period']==i and type(x['period'])is int)
    ok(set(x['status'])==set(TEAMS) and all(z in ('ready','missing','invalid','overlap')for z in x['status'].values()))
    entry=clocks[0]is not None and all(z=='ready'for z in x['status'].values())
    ok(isinstance(x['entries'],list) and type(x['prices'])is list and len(x['prices'])==2)
    ok(not x['entries']or clocks[0]is not None)
    for r in x['entries']:
        ok(x['status'][r['team']]=='ready')
        ok(r['at']<=clocks[0]['asof']<=clocks[0]['received']<=r['valid_until'])
    chosen,counts=selection(x['entries'] if entry else [],i)
    pairs=[]
    for a,z in chosen:
        q=leg(a,x['prices'],clocks,i)
        c=leg(z,x['prices'],clocks,i)if z else None
        pairs.append(dict(choice=q,peer=c,factor=ratio(a,z)if z else None))
    expected={w['symbol']for duo in chosen for w in duo if w}
    for stage,z in enumerate(x['prices'],1):
        ok(type(z)is dict and set(z)<=expected and all(type(v)is dict and k==v['symbol']for k,v in z.items()))
        ok(not z or clocks[stage]is not None)
    if rhythm in ('restart','sequence'):
        ok(not any(x['prices']),'inconsistent sequence')
    score=[accounting(pairs,b,entry and rhythm=='verified',entry) for b in COSTS]
    policy=Counter(v['choice']['gate'] for v in pairs)
    normal,free,stress=score
    tests={'positive':positive(normal['late']),'timing':positive(normal['extra']),'stress':positive(stress['late']),
           'without_best':positive(normal['less_best'])}
    time_result=status(tests.values())
    factors=[z['factor']for z in pairs]
    ratio_ok=status([None if r is None else r<=4 for r in factors])if factors else 'unknown'
    tests.update(close_match=dict(met=True,failed=False,unknown=None)[ratio_ok],
        ahead=positive(normal['advantage']),extra=positive(normal['increment']))
    ok(all(not z['matched']or z['extra']==z['increment']+z['peer_extra']for z in score))
    return dict(period=i,cutoff=schedule(i)[0][1],hours=DURATIONS[i],clock=rhythm,entry=entry,invalid=[t for t in TEAMS if x['status'][t]!='ready'],
                status=x['status'],counts=counts,checks=tests,timing=time_result,selection=status(tests.values()),pairs=pairs,
                limits={z:policy[z]for z in ('fits','over','unknown')},scenarios=score)
def evaluate(xs):
    ok(len(xs)==4)
    late=[x['clocks'][-1] for x in xs]
    ok(all(t==late[0]for t in late))
    comparisons=[assess(x,i)for i,x in enumerate(xs)]
    last={}
    for a in comparisons:
        for pair in a['pairs']:
            for q in (pair['choice'],pair['peer']):
                if q and q['late']:
                    key=(q['symbol'],q['team'])
                    ok(last.setdefault(key,q['late'])==q['late'],'end mismatch')
    return dec(dict(first=START,end=END,outputs=comparisons))
