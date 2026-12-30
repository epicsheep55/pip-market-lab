"""Compare historical data with equal cutoffs. No requests or retroactive signals."""
from pathlib import Path
from decimal import Decimal as D
from collections import Counter
import runpy,json
HERE=Path(__file__).resolve().parent
M=runpy.run_path(str(HERE.parent/'quality.py'))
need,sha,load,qualify,clock=(M[k] for k in ('need','sha','load','qualify','clock'))
def aggregate(items):
    out=[]
    stats={}
    for group in ('movers','regular'):
        members=[r for r in items if r['group']==group]
        values={'n':len(members)}
        for mode in ('iex','sip'):
            states=Counter(x[mode]['reason'] for x in members)
            values[mode]=dict(states)
            values[mode+'_pass']=[x['symbol'] for x in members if x[mode]['reason']=='pass']
        values['paired_fields']=[x['symbol']for x in members if x.get('tighter')is not None]
        values['sip_tighter']=[x['symbol']for x in members if x.get('tighter')=='sip']
        values['either_pass']=[x['symbol']for x in members if x['iex']['reason']=='pass' or x['sip']['reason']=='pass']
        values['both_pass']=[x['symbol']for x in members if x['iex']['reason']=='pass' and x['sip']['reason']=='pass']
        values['no_fresh_iex']=[x['symbol']for x in members if x['iex']['reason'] in ('unobserved','missing')]
        stats[group]=values
        out.append(f"{len(values['iex_pass'])} versus {len(values['sip_pass'])} of {len(members)} {'movers' if group=='movers' else 'regular names'}")
    return stats,'At 17:40:08 UTC, IEX versus consolidated quotes passed for '+' and '.join(out)+'. The five-second windows match exactly. Delayed records were available only later and cannot authorize a trade.'
def score():
    M['rates']()
    path=HERE/'Quotes.json'
    d=load('tape/Quotes.json')
    original=load('contrast/Result.json')
    groups={x['symbol']:x['group']for x in original['rows']}
    symbols=sorted(groups)
    need(len(symbols)==28 and Counter(groups.values())==Counter(movers=10,regular=18) and symbols==d['symbols'],'Roster')
    need(d['orders']==0 and d['research_only']is True and d['endpoint']=='Alpaca Trading Paper','Scope')
    need(d['source_sha256']==sha(HERE/'pair.py') and d['plan_sha256']==sha(HERE/'Plan.md'),'Plan')
    need(d['start']=='2026-12-30T17:40:03Z' and d['end']=='2026-12-30T17:40:08Z','Window')
    pairs=[(s,f)for s in symbols for f in ('iex','sip')]
    received=[(r['symbol'],r['feed'])for r in d['rows']]
    need(received==pairs[:len(received)] and len(received)<=d['queries']<=min(56,len(received)+1),'Duplicate or missing rows')
    ts=[clock(d['started'])]+[clock(x['seen']) for x in d['rows']]+[clock(d['ended'])]
    need(min(ts)>=clock('2026-12-30T17:56:00Z') and ts==sorted(ts),'Availability timing')
    lookup=dict(zip(received,d['rows']))
    rows=[]
    for sym in symbols:
        a,b=(qualify(lookup.get((sym,feed)),sym,feed,d['end']) for feed in ('iex','sip'))
        row=dict(symbol=sym,group=groups[sym],iex=a,sip=b)
        if all('bid'in v for v in (a,b)):
            l=(D(a['ask'])-D(a['bid']))*(D(b['ask'])+D(b['bid']))
            r=(D(b['ask'])-D(b['bid']))*(D(a['ask'])+D(a['bid']))
            row['tighter']='iex'if l<r else 'sip'if r<l else 'equal'
        rows.append(row)
    groups,text=aggregate(rows)
    full=(len(received)==56 and d['coverage']=='requested' and 'error'not in d)
    if not full:text='Incomplete delayed evidence. '+str(len(received))+' of 56 quote checks returned. Remaining symbols have no outcome.'
    return dict(research_only=True,orders=0,input_sha256=sha(path),requested=d['queries'],returned=len(received),complete=full,
                asof=d['end'],seen=d['ended'],groups=groups,rows=rows,summary=text)
if __name__=='__main__':print(json.dumps(score(),indent=2,sort_keys=True))
