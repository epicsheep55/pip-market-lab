"""Replay previously observed public prices without network or broker access."""
from pathlib import Path
from decimal import Decimal as D, localcontext
from collections import Counter
import runpy, json
HERE=Path(__file__).resolve().parent
M=runpy.run_path(str(HERE.parent/'quality.py'))
need,sha,load,qualify=(M[k] for k in ('need','sha','load','qualify'))
def cash(x):return format(x,'.10f')
def summarize(rows,fee):
    fee_rate=D(fee)/10000
    observations=[]
    for r in rows:
        if r['state']!='pair':continue
        e,f=r['entry'],r['exit']
        a,b,c,d=map(D,(e['ask'],e['bid'],f['bid'],f['ask']))
        quantity=1/a
        mid=quantity*(c+d-a-b)/2
        gap=quantity*(a-b+d-c)/2
        gross=c/a-1
        charges=fee_rate*(1+c/a)
        net=gross-charges
        need(abs(mid-gap-gross)<D('1e-35'),'Execution breakdown')
        observations.append((r['day'],mid,gap,gross,charges,net))
    if not observations:return dict(rate=fee,matched=0)
    best=max(observations,key=lambda x:x[-1])
    total=sum(x[-1] for x in observations)
    match=len(observations)
    before=sum(x[3] for x in observations)
    return dict(rate=fee,matched=match,positive=sum(x[-1]>0 for x in observations),negative=sum(x[-1]<0 for x in observations),
                midpoint_change=cash(sum(x[1] for x in observations)),spread_cost=cash(sum(x[2] for x in observations)),
                before_fees=cash(before),charges=cash(sum(x[4] for x in observations)),matched_net=cash(total),
                full_net=cash(total) if match==20 else None,mean_percent=cash(total*100/match),
                best_day=best[0],best_dollars=cash(best[-1]),excluding_best=cash(total-best[-1]),
                break_even_bps=cash(10000*before/(match*2+before)),
                net_by_day={r[0]:cash(r[-1]) for r in observations})
def score():
    M['rates']()
    d=load('history/History.json')
    need(sha(HERE/'History.json')=='18ea6e66c79022ab3debee62fec450cf069d00f89ee211afc7fa815184f574eb','History changed')
    need(d['feed']=='sip' and d['symbol']=='AAPL' and d['currency']=='USD' and d['orders']==0 and d['research_only'] is True,'Source')
    for f,k in [('Plan.md','plan'),('Calendar.json','calendar'),('read_once.py','script')]:need(sha(HERE/f)==d[k],'Manifest')
    sessions=load('history/Calendar.json')['sessions']
    days=[x['date']for x in sessions if x['close']=='16:00' and x['open']=='09:30']
    need(days==d['dates']==sorted(set(days)) and len(days)==20 and d['requests']==40,'Dates changed')
    schedule=[(x,k)for x in days for k in ('entry','exit')]
    need(schedule==[(x['day'],x['slot'])for x in d['rows']],'Slot coverage')
    rows=[]
    for i,x in enumerate(days):
        a,b=d['rows'][2*i:2*i+2]
        early=qualify(a,'AAPL','sip',x+'T17:38:10Z')
        late=qualify(b,'AAPL','sip',x+'T17:53:10Z')
        state='pair'
        if early['reason']!='pass':state='no entry'
        elif D(early['ask_size'])*D(early['ask'])<1:state='entry too small'
        elif late['reason']!='pass':state='unpriced sale'
        elif D(late['bid_size'])*D(early['ask'])<1:state='sale too small'
        rows.append(dict(day=x,entry=early,exit=late,state=state))
    return dict(research_only=True,orders=0,symbol='AAPL',feed='SIP historical',start=days[0],last=days[-1],
                observations=len(days),totals=dict(Counter(r['state'] for r in rows)),source=sha(HERE/'History.json'),
                basis='Separate $1 examples. The capped $8 case never enters. No live entitlement or order.',
                comparisons=[summarize(rows,k) for k in (0,5,20)],pairs=rows)
def run():
    with localcontext() as context:
        context.prec=46
        return score()
if __name__=='__main__':print(json.dumps(run(),sort_keys=True,indent=2))
