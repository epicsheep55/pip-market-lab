"""Separate exact reference for released four-reading delayed-move studies only.
No capture, schedule runner, wallet, network or access to the principal implementation.
Public records are caller-supplied; source freshness outside the saved schema is unverifiable.
"""
from datetime import datetime, timezone
from fractions import Fraction as Q
from collections import Counter
from statistics import mean

PRIMARY=('BNB','BTC','ETH','SOL','XRP')
OTHER=('JUP','ORCA','PYTH','RAY','RENDER')
SETS={'majors':PRIMARY,'related':OTHER}
TEAMS={k:'majors' for k in PRIMARY}|{'JUP':'defi','RAY':'defi','ORCA':'defi','PYTH':'infrastructure','RENDER':'ai'}
RISKS={'MARKET_RISK','LIQUIDITY_DATA'}
NAMES=RISKS|set('TURNOVER ACTIVITY DIRECTION RANGE_POSITION VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M'.split())
ORIGIN=int(datetime(2026,12,27,19,0,tzinfo=timezone.utc).timestamp())
DUE=tuple(ORIGIN+60*(180*b+80*j+20*t) for b in range(6) for j in range(2) for t in range(4))
TICKET=Q(41,50)
ASSERTED=('decision_flag','entry_flag','entry_min','sale_min','ask_quantity','bid_quantity')

def valid(ok,reason):
    if not ok:raise ValueError(reason)

def exact(n):
    valid(type(n) in (int,float,Q),'unsupported numeric value')
    out=Q(str(n))
    valid(abs(out)<10**31,'out of bounds')
    return out

def cast(quote,name,made,until):
    valid(quote['symbol']==name+'USDT' and quote['base']==name and quote['team']==TEAMS[name]
          and quote['quote']=='USDT','symbol or group')
    stamp,expiry=map(lambda k:exact(quote[k]),('at','valid_until'))
    valid(0<stamp<=made<=until<=expiry and until-stamp<=120 and expiry-stamp<=Q('120.00001'),'quote timing')
    bid,ask,bq,aq=[exact(quote[k]) for k in ('bid','ask','bid_size','ask_size')]
    valid(0<bid<ask and min(aq,bq)>0,'quote')
    floor=None if quote['min_order'] is None else exact(quote['min_order'])
    valid(floor is None or floor>0,'minimum')
    ballot=quote['votes']
    valid(type(ballot)is list and len(ballot)==12,'ballot')
    by={item['agent']:item['vote'] for item in ballot}
    valid(set(by)==NAMES and set(by.values())<={'YES','NO','WAIT'},'voters')
    denied={k for k in RISKS if by[k]!='YES'}
    reasons=quote['vetoes']
    valid(type(reasons)is list and len(reasons)==len(denied) and set(reasons)==denied,'veto')
    tally=Counter(by.values())
    valid(type(quote['yes']) is type(quote['waiting']) is int and
          (quote['yes'],quote['waiting'])==(tally['YES'],tally['WAIT']),'tally')
    eligible=not denied and not tally['WAIT']
    passed=eligible and tally['YES']>=10
    valid(quote['passed'] is passed,'flag')
    return dict(mid=(bid+ask)/2,eligible=eligible,passed=passed,at=stamp,
                yes=tally['YES'],bid=bid,ask=ask,bid_qty=bq,ask_qty=aq,floor=floor)

def phase(packets,i,names,process,prior):
    p=packets.get(i)
    valid(type(p) is dict and p.get('state')=='ready','unavailable')
    valid(type(p['index'])is int and p['index']==i and type(p['scheduled']) is int and p['scheduled']==DUE[i],'calendar')
    sent,received,asof,start=[exact(p[k]) for k in ('sent','received','as_of','started')]
    valid(DUE[i]<=sent<=received<DUE[i]+90 and received-sent<=8,'arrival window')
    valid(0<start<=asof<=received and received-asof<=120,'screen clock')
    att=p['health']
    valid(set(att)=={'checked_at','healthy','guardian_fresh','supervisor_fresh','workers_online','workers_with_recent_ballots','mode'},'health fields')
    valid(all(att[k] is True for k in ('healthy','guardian_fresh','supervisor_fresh')) and att['mode']=='watch-only','health')
    valid(all(type(att[k]) is int and att[k]==12 for k in ('workers_online','workers_with_recent_ballots')),'workers')
    inspected=exact(att['checked_at'])
    checked=exact(p['checked'])
    valid(DUE[i]<=inspected<=checked<=sent and sent-inspected<=15 and start<=inspected,'health age')
    for field in ('packet_sha256','seal'):
        h=p[field]
        valid(type(h) is str and len(h)==64 and set(h)<=set("0123456789abcdef"),'receipt')
    valid(set(p['rows'])==set(TEAMS),'roster')
    valid(type(p['cycle'])is int and p['cycle']>0,'cycle')
    valid(start==process or process is None,'process changed')
    output={}
    for name in names:
        results=p['rows'][name]
        valid(type(results) is list and len(results)==1,'absent or repeated symbol')
        q=cast(results[0],name,asof,received)
        if prior is not None:valid(prior[name]['at']<q['at'],'duplicate source')
        output[name]=q
    return output,start

def entry(first,decision):
    ranked=[(decision[name]['mid']/first[name]['mid'],name) for name in decision if decision[name]['eligible']]
    ranked.sort(key=lambda x:(-x[0],x[1]))
    return [name for move,name in ranked]

def quartet(packets,index,names):
    valid(type(index) is int and 0<=index<12,'index')
    out={'index':index,'status':'missing','chosen':None,'members':None}
    panels=[]
    process=None
    for stage in range(4):
        try:
            panel,process=phase(packets,4*index+stage,names,process,panels[-1] if panels else None)
        except (KeyError,ValueError,TypeError,OverflowError) as err:
            out.update(which=stage,reason=str(err))
            return out
        panels.append(panel)
        if stage==1:
            menu=entry(*panels)
            out['members']=menu
            if menu:
                name=menu[0]
                out.update(chosen=name,yes=panel[name]['yes'],signal=panel[name]['mid']/panels[0][name]['mid']-1)
        if stage==2 and out['chosen']:
            out.update(durable=panel[name]['passed'] and panels[1][name]['passed'],
                       waiting=panel[name]['mid']/panels[1][name]['mid']-1)
    if not menu:return out|{'status':'empty'}
    first,decision,buy,end=panels
    lhs,rhs=buy[name],end[name]
    quantity=TICKET/lhs['ask']
    def fits(notional,q):
        return None if q['floor'] is None else notional>=q['floor']
    gates=(decision[name]['passed'],lhs['passed'],fits(TICKET,lhs),fits(rhs['bid']*quantity,rhs),
           lhs['ask_qty']>=quantity,rhs['bid_qty']>=quantity)
    out.update(status='single' if len(menu)==1 else 'paired',gates=dict(zip(ASSERTED,gates)),
               midpoint=rhs['mid']/lhs['mid']-1,necessary=all(v is True for v in gates),cases={})
    gross={k:end[k]['bid']/buy[k]['ask'] for k in menu}
    for bp in (0,20,50):
        net={k:Q(10000-bp,10000)*v-1 for k,v in gross.items()}
        basket=mean(net.values())
        out['cases'][str(bp)]=dict(leader=net[name],equal=basket,gap=net[name]-basket,returns=net)
    return out

def stats(rows,bp=20):
    included=[x for x in rows if x['status']=='paired']
    values=[x['cases'][str(bp)] for x in included]
    average=lambda seq:mean(seq) if seq else None
    return dict(n=len(values),wins=sum(x['leader']>0 for x in values),
                ahead=sum(x['gap']>0 for x in values),
                mid=average([r['midpoint']for r in included]),
                signal=average([r['signal']for r in included]),
                delayed=average([r['waiting']for r in included]),
                **{k:average([z[k]for z in values])for k in ('leader','equal','gap')})

def report(rows,common):
    observations=[r for r in rows if r['status']=='paired']
    blocks=[stats([z for z in rows if z['index']//2==b]) for b in range(6)]
    intact=[i for i,b in enumerate(blocks) if b['n']==2]
    misses=[i for i in intact if not(blocks[i]['leader']>0 and blocks[i]['gap']>0)]
    criterion='failed' if misses else 'met' if len(intact)==6 else 'incomplete'
    leaders={r['chosen'] for r in observations}
    return dict(counts=dict(Counter(z['status'] for z in rows)),criteria=criterion,
                nonpositive=misses,complete_blocks=intact,byblock=blocks,
                primary=stats(rows),sensitivity={str(k):stats(rows,k)for k in (0,20,50)},
                joint=stats([r for r in rows if r['index'] in common]),
                flagged=stats([r for r in observations if r['durable']]),
                clearing=[r['index']for r in observations if r['necessary']],
                gate_fails={k:sum(r['gates'][k] is False for r in observations) for k in ASSERTED},
                gate_unknown={k:sum(r['gates'][k] is None for r in observations) for k in ('entry_min','sale_min')},
                exclude_block={str(i):stats([r for r in rows if r['index']//2!=i])for i in intact},
                exclude_coin={s:stats([r for r in rows if r['chosen']!=s]) for s in sorted(leaders)})

def compare(packets,through=12):
    valid(type(through)is int and 1<=through<=12,'not a closed prefix')
    data={g:[quartet(packets,j,names) for j in range(through)] for g,names in SETS.items()}
    joint=[i for i in range(through)if all(rows[i]['status']=='paired'for rows in data.values())]
    return dict(joint=joint,through=through,rows=data,summary={g:report(rows,joint) for g,rows in data.items()})
