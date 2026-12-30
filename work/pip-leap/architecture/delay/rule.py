"""Costed, delayed comparison of a fixed momentum rule with equal allocation and cash.
Pure Python arithmetic, no external data access. All time comparisons use epoch seconds.
"""
from fractions import Fraction as F
from collections import Counter
from datetime import datetime,timezone
from math import isfinite

ORIGIN=int(datetime(2026,12,27,19,tzinfo=timezone.utc).timestamp())
GROUPS={'majors':('BNB','BTC','ETH','SOL','XRP'),'related':('JUP','ORCA','PYTH','RAY','RENDER')}
COINS=sum(GROUPS.values(),())
MAP={**dict.fromkeys(GROUPS['majors'],'majors'),**dict.fromkeys(('JUP','RAY','ORCA'),'defi'),'PYTH':'infrastructure','RENDER':'ai'}
ROLES=tuple('MARKET_RISK LIQUIDITY_DATA TURNOVER ACTIVITY DIRECTION RANGE_POSITION VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M'.split())
TRIAD=(0,20,50)
TICKET=F('0.82')
def require(ok,code):
    if not ok: raise ValueError(code)
def number(value):
    return type(value) in (int,float) and abs(value)<1e31 and isfinite(value)
def exact(x):
    require(number(x),'number')
    return F(str(x))
def scheduled(i):
    require(type(i)is int and 0<=i<48,'index')
    return ORIGIN+(i//8*9+i%8)*1200
def check_row(r,coin,asof,received):
    need={'at','valid_until','base','quote','symbol','team','bid','ask','bid_size','ask_size','min_order','yes','waiting','votes','passed','vetoes'}
    require(type(r)is dict and set(r)>=need,'incomplete')
    require((r['symbol'],r['base'],r['quote'],r['team'])==(coin+'USDT',coin,'USDT',MAP[coin]),'symbol')
    require(all(number(r[k])and r[k]>0 for k in ('at','valid_until','bid','ask','bid_size','ask_size')),'bad_price')
    require(r['bid']<r['ask'],'crossed')
    require(r['min_order']is None or (number(r['min_order'])and 0<r['min_order']),'minimum')
    require(r['at']<=asof<=received<=r['valid_until']<=r['at']+120.00001 and received-r['at']<=120,'stale')
    panel=r['votes']
    require(type(panel)is list and len(panel)==12 and all(type(q)is dict and q.get('agent')in ROLES and q.get('vote')in ('YES','NO','WAIT')for q in panel),'ballots')
    by={v['agent']:v['vote']for v in panel}
    require(set(by)==set(ROLES),'roles')
    c=Counter(by.values())
    require(type(r['yes'])is type(r['waiting'])is int and (c['YES'],c['WAIT'])==(r['yes'],r['waiting']),'tally')
    require(type(r['vetoes'])is list and all(k in ROLES[:2]for k in r['vetoes'])and
            sorted(r['vetoes'])==sorted(k for k in ROLES[:2]if by[k]!='YES'),'veto_disagrees')
    clear=not c['WAIT'] and all(by[k]=='YES'for k in ROLES[:2])
    require(r['passed']is(clear and c['YES']>=10),'public_flag')
    return clear
def midpoint(r):
    return (exact(r['bid'])+exact(r['ask']))/2
def mean_or(seq):
    return sum(seq,F(0))/len(seq)if seq else None
def value(a,b,cost):
    require(type(cost)is int and cost in TRIAD,'cost')
    return exact(b['bid'])/exact(a['ask'])*F(10000-cost,10000)-1
def nominate(first,second,eligible):
    """See only S0 and S1. Never drop a candidate based on the entry or sale."""
    scores={k:midpoint(second[k])/midpoint(first[k])-1 for k in eligible}
    order=sorted(eligible,key=lambda k:(-scores[k],k+'USDT'))
    return order,scores
def requirements(decision,entry,exit_row):
    sale_qty=TICKET/exact(entry['ask'])
    gross=sale_qty*exact(exit_row['bid'])
    return {
      'decision_flag':decision['passed'],
      'entry_flag':entry['passed'],
      'entry_min':None if entry['min_order']is None else TICKET>=exact(entry['min_order']),
      'sale_min':None if exit_row['min_order']is None else gross>=exact(exit_row['min_order']),
      'ask_quantity':sale_qty<=exact(entry['ask_size']),
      'bid_quantity':sale_qty<=exact(exit_row['bid_size'])}
def at_one(packets,i,group):
    """One sequence, preserving the name chosen when any later evidence is missing."""
    require(type(i)is int and 0<=i<12 and group in GROUPS,'sequence')
    coords=[4*i+a for a in range(4)]
    g=GROUPS[group]
    errors=[]
    valid=[{}for _ in coords]
    flags=[{}for _ in coords]
    boot=None
    for j,k in enumerate(coords):
        p=packets.get(k)
        if not p or p.get('state')!='ready':
            errors.append((j,'all','no_packet'))
            continue
        require(p['index']==k and scheduled(k)<=p['sent']<=p['received']<scheduled(k)+90,'sequence_clock')
        require(p['sent']>=p['as_of']-8 and 0<=p['received']-p['as_of']<=120,'as_of')
        if boot is None:boot=p['started']
        if boot!=p['started']:
            errors.append((j,'all','restart'))
            continue
        for c in g:
            l=p['rows'].get(c,[])
            try:
                require(len(l)==1,'missing'if not l else 'duplicates')
                ok=check_row(l[0],c,p['as_of'],p['received'])
                if j and c in valid[j-1]:
                    require(valid[j-1][c]['at']<l[0]['at'],'time_order')
            except ValueError as e:
                errors.append((j,c,str(e)))
                continue
            valid[j][c]=l[0]
            flags[j][c]=ok
    ans={'sequence':i,'block':i//2,'group':group,'errors':errors,'state':'missing','chosen':None,
        'eligible':None,'durable':None,'supported':False,'first':scheduled(i*4)}
    if any(e[0]in(0,1)for e in errors):return ans
    a,b,c,d=valid
    eligible,scores=nominate(a,b,[coin for coin in g if flags[1][coin]])
    ans.update(eligible=eligible,scores=scores)
    if not eligible:
        if not errors:ans['state']='empty'
        return ans
    win=eligible[0]
    ans.update(chosen=win,decision_yes=b[win]['yes'],decision_pass=b[win]['passed'],signal=scores[win])
    if win in c:
        ans.update(durable=b[win]['passed']and c[win]['passed'],entry_yes=c[win]['yes'],entry_pass=c[win]['passed'],
                   delayed=midpoint(c[win])/midpoint(b[win])-1)
    if errors:return ans
    gates=requirements(b[win],c[win],d[win])
    test=len(eligible)>=2
    ans.update(state='paired' if test else 'single',supported=test,gates=gates,
         necessary=all(x is True for x in gates.values()),
         mid=midpoint(d[win])/midpoint(c[win])-1,
         entry=exact(c[win]['ask']),sale=exact(d[win]['bid']),
         entry_min=c[win]['min_order'],sale_min=d[win]['min_order'])
    ans['cases']={}
    for cost in TRIAD:
        ret={name:value(c[name],d[name],cost)for name in eligible}
        mix=mean_or(list(ret.values()))
        ans['cases'][str(cost)]={'returns':ret,'leader':ret[win],'equal':mix,'gap':ret[win]-mix}
    return ans
def result(rows,cost=20):
    keep=[x for x in rows if x['supported']]
    cases=[x['cases'][str(cost)]for x in keep]
    return dict(n=len(keep),wins=sum(x['leader']>0 for x in cases),ahead=sum(x['gap']>0 for x in cases),
         **{k:mean_or([x[k]for x in cases])for k in ('leader','equal','gap')},
         mid=mean_or([x['mid']for x in keep]),signal=mean_or([x['signal']for x in keep]),
         delayed=mean_or([x['delayed']for x in keep]))
def summary(rows,scope):
    kept=[x for x in rows if x['supported']]
    byblock=[result([x for x in kept if x['block']==k])for k in range(6)]
    full=[k for k,x in enumerate(byblock)if x['n']==2]
    nonpositive=[k for k in full if min(byblock[k]['gap'],byblock[k]['leader'])<=0]
    return dict(counts=dict(Counter(x['state']for x in rows)),
      criteria='failed'if nonpositive else 'met' if len(full)==6 else 'incomplete',
      nonpositive=nonpositive,complete_blocks=full,byblock=byblock,
      primary=result(kept),sensitivity={str(c):result(kept,c)for c in TRIAD},
      clearing=[r['sequence']for r in kept if r['necessary']],
      gate_fails={k:sum(r['gates'][k]is False for r in kept)for k in ('decision_flag','entry_flag','entry_min','sale_min','ask_quantity','bid_quantity')},
      gate_unknown={k:sum(r['gates'][k]is None for r in kept)for k in ('entry_min','sale_min')},
      flagged=result([x for x in kept if x['durable']]),
      exclude_block={str(k):result([x for x in kept if x['block']!=k])for k in full},
      exclude_coin={s:result([x for x in kept if x['chosen']!=s])for s in sorted({x['chosen']for x in kept})},
      joint=result([x for x in kept if x['sequence']in scope]))
def study(packets,through=12):
    require(type(through)is int and 1<=through<=12,'period')
    rows={g:[at_one(packets,i,g)for i in range(through)]for g in GROUPS}
    in_common=sorted(set.intersection(*[{x['sequence']for x in a if x['supported']}for a in rows.values()]))
    return dict(joint=in_common,through=through,rows=rows,summary={g:summary(a,in_common)for g,a in rows.items()})
