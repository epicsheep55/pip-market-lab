"""Read-only receipt and ledger review. Run from the project root using Python 3.11 or newer.
No imports from the project. No external requests, file writes or order actions.
"""
from pathlib import Path
from hashlib import sha256
from decimal import Decimal as D
from datetime import datetime,timezone
from collections import Counter
import json,math,struct
# Regenerate receipt tests using local static public inputs. No project imports or network.
S=Path('work/pip-lab-v1')
R=S/'run01'
def check(q,n):
    if not q: raise ValueError(n)
def read(p):return json.loads(p.read_bytes())
def sha(p):return sha256(p.read_bytes()).hexdigest()
def t(s):return int(datetime.fromisoformat(s+'-01').replace(tzinfo=timezone.utc).timestamp())
p=read(S/'protocol.json')['data']
rec=read(R/'receipt.json')
check(rec['plan']==sha(S/'protocol.json'),'protocol')
check(sha(S/'Study.md')==p['spec'],'spec')
for fn,h in p['rules'].items():check(sha(S/'engine'/fn)==h,fn)
check(rec['digest']==sha(R/'outcomes.json'),'outcomes')
tapes={}
for group,files in p['sources'].items():
    for suf,hsh in files.items():
        check(sha(S/'inputs'/f'{group}.{suf}')==hsh,group+suf)
    meta=read(S/'inputs'/f'{group}.json')
    raw=(S/'inputs'/f'{group}.bin').read_bytes()
    check(meta['symbols']==sorted(meta['symbols']) and len(raw)==7*meta['hours']*56,'tape')
    tapes[group]=(meta,raw)
check(sha(S/'teams'/'mood'/'daily.csv')==p['mood'],'sentiment hash')
def at(g,symbol,tm):
    meta,buf=tapes[g]
    i=(tm-meta['start'])//3600
    check(tm%3600==0 and 0<=i<meta['hours'],'tape range')
    return struct.unpack_from('<7d',buf,(meta['symbols'].index(symbol)*meta['hours']+i)*56)
def from_tape(g,symbol,entry,h):
    first=at(g,symbol,entry)[0]
    check(first>0,'entry open')
    for tm in range(entry,entry+h,3600):
        o,_,low,*_=at(g,symbol,tm)
        if o<=0:return 'unpriced',tm,0
        if low<=first*.85:return 'stop',tm,min(.85,o/first)
    last=at(g,symbol,entry+h)[0]
    return ('time',entry+h,last/first) if last>0 else ('unpriced',entry+h,0)
def score(x,r,b,f):
    a=(10000-b)/10000
    return math.floor(x*(a*a)*r)-x-2*f
rows=read(R/'outcomes.json')
def key(z):return z['id'],z['group'],z['phase'],z['scenario']
index={key(v):v for v in rows}
check(len(index)==len(rows)==216,'unique')
tally=Counter()
tests=[]; boundaries=[]
for record in rec['records']:
    i=record['worker'];fn=R/f'arm-{i:02}.json'
    check(sha(fn)==record['sha'],'arm sha')
    arm=read(fn);check(arm['arm']==i and arm['plan']==rec['plan'],'plan')
    for g,b in arm['books'].items():
        check(b['label']==p['arms'][i-1] and b['duration']==p['hours'][i-1],'arm')
        for v in b['outcomes']:
            k=key(v)
            trades=v['trades'];summary={a:z for a,z in v.items() if a!='trades'}
            check(k in index and index.pop(k)==summary and v['id']==i and v['group']==g,'summary')
            check([v['scenario'],v['bps'],v['fee']] in p['scenarios'],'cost case')
            left,right=t(v['start']),t(v['end'])
            start=8000000;cash=peak=start;draw=0;fee=v['fee'];until=left-1
            sol=next(s for s in tapes[g][0]['symbols'] if s.startswith('SOLUS'))
            bh0=at(g,sol,left+3600)[0];bh1=at(g,sol,right-3600)[0]
            bh=score(620000,bh1/bh0,v['bps'],fee) if min(bh0,bh1)>0 else None
            check(bh==v['hold_sol'],'holding benchmark')
            check(v['audit']['signals']==sum(q for field,q in v['audit'].items() if field not in ('reviews','signals')),'attempt partition')
            pnl=[];costfloat=0;h=b['duration']*3600;cost=0
            for decision,sym,entry,exit_at,kind,stake,r,net,post in trades:
                check(left<=decision and decision%21600==0 and decision>until and entry==decision+3600,'timing')
                check(entry+h<right and entry<=exit_at<=entry+h and kind in ('time','stop') and (kind=='time')==(exit_at==entry+h),'exit')
                check(stake==min(620000,((min(820000,cash//10)-2*fee)//10000)*10000) and stake>=420000,'sizing')
                event,actual_end,ratio=from_tape(g,sym,entry,h)
                check(event==kind and actual_end==exit_at and round(ratio,12)==r,'raw tape exit')
                check(score(stake,ratio,v['bps'],fee)==net,'raw tape pnl')
                gross=D(stake)*D(str(r));calc=gross*(1-D(v['bps'])/10000)**2
                delta=int(calc)-stake-2*fee-net
                if delta:
                    check(abs(delta)==1 and abs(calc-calc.to_integral_value())<D('0.000001'),'beyond ratio precision')
                    tally['rounded_sale_boundary_cases']+=1
                    boundaries.append(dict(key=list(k),event='net',symbol=sym,decision_utc=datetime.fromtimestamp(decision,timezone.utc).isoformat(),saved_ratio=str(r),expected_minus_reported_micro=delta,decimal_gross=str(calc)))
                check(post==cash+net and post>=0,'balance')
                pnl.append(net);cash=post;peak=max(peak,cash);draw=max(draw,peak-cash);until=exit_at
                if int(gross)!=int(stake*r):boundaries.append(dict(key=list(k),event='cost',symbol=sym,decision_utc=datetime.fromtimestamp(decision,timezone.utc).isoformat(),saved_ratio=str(r),expected_minus_reported_micro=int(gross)-int(stake*r),decimal_gross=str(gross)))
                cost+=int(gross)-stake-net
                costfloat+=int(stake*r)-stake-net
            z=v['unresolved']
            check(v['n']==len(pnl) and v['wins']==sum(a>0 for a in pnl) and v['flat']==pnl.count(0),'counts')
            check(v['closed_net']==cash-start==sum(pnl) and v['draw']==draw,'settled')
            check(v['without_best']==(sum(pnl)-max(pnl) if len(pnl)>1 else None),'deletion')
            check(v['net']==(None if z else cash-start),'terminal')
            check(costfloat==v['cost_total'],'float cost total')
            if z:
                why,missing,_=from_tape(g,z['asset'],z['entry'],h)
                check(why=='unpriced' and z['unknown']==missing,'unresolved tape')
                check(z['decision']>until and z['entry']==z['decision']+3600 and z['entry']<=z['unknown']<=z['entry']+h<right,'gap')
            tally['scenario_paths']+=1;tally['unresolved']+=int(z is not None);tally['ledger_rows_including_reused_scenarios']+=len(trades)
            tally['cost_total_boundary_delta_micro']+=abs(cost-v['cost_total'])
            tally['positive_complete']+=int(v['net'] is not None and v['net']>0)
check(not index,'missing')
ix={key(v):v for v in rows}
for g in p['periods']:
    for i in range(1,13):
        a,b=[ix[i,g,w,'standard'] for w in ['validation','later']]
        c=ix[i,g,'later','stress']
        test=lambda x: x['net'] is not None and x['n']>=100 and x['net']>max(0,x['hold_sol']) and x['without_best']>0
        if test(a) and test(b) and c['net'] is not None and c['net']>0:tests.append([g,i])
stats=[]
for g in p['periods']:
    for w in ['validation','later']:
        rr=[ix[i,g,w,'standard'] for i in range(1,13)]
        ok=[r for r in rr if r['net'] is not None]
        stats.append(dict(basket=g,window=w,complete=len(ok),positive_ids=[r['id']for r in ok if r['net']>0],completed_100_ids=[r['id']for r in ok if r['n']>=100],unresolved_ids=[r['id']for r in rr if r['net'] is None]))
result=dict(method='All scenario ledgers checked against frozen public hourly price tapes for reported entries, exits, assumed charges, stop chronology, gaps, settlement, SOL comparison, totals and acceptance. No strategy generation, source publication history or external fills were independently recreated. Boundary rows identify differences when the displayed ratio or a decimal amount replaces the stored floating calculation.',boundary_cases=boundaries,receipts={'protocol.json':rec['plan'],'run01/outcomes.json':rec['digest'],'run01/receipt.json':sha(R/'receipt.json'),'Study.md':p['spec']},tally=dict(tally),qualified_candidates=tests,standard=stats)
# A six-hour decision grid with an extra hour before entry and no same-hour re-entry.
caps=[]
for duration in sorted(set(p['hours'])):
    check(duration%6==0,'grid assumptions')
    span=duration+6
    required=100*span-4
    grid=list(range(0,184*24,6))
    def count(first_stops):
        busy=-1
        n=0
        for i in grid:
            if busy>=i or i+1+duration>=184*24: continue
            busy=i+1+(0 if n<first_stops else duration)
            n+=1
        return n
    minimum=max(0,math.ceil((required-184*24)/duration))
    check(count(0)==(184*24+4)//span,'time-only capacity')
    check(count(minimum)>=100 and (minimum==0 or count(minimum-1)<100),'early stop bound')
    caps.append(dict(hold_hours=duration,hours_for_100_timed_exits=required,
                     max_timed_exits_in_184_days=count(0),minimum_early_stops_for_100_in_184_days=minimum))
result['calendar_capacity']=caps
result['calendar_conditions']='Six-hour decisions from hour zero. One position. One-hour lag. Every eligible decision has a signal and a price. Even the earliest stop occurs in its entry hour. Each can save at most the holding duration. Actual availability can only lower capacity.'
result['arm10']=[{k:v[k] for k in ('group','phase','scenario','n','net','without_best','hold_sol')} for v in rows if v['id']==10 and v['phase']!='explore' and v['scenario']!='lower']
result['net_units']='Microdollars. Tally counts paths including correlated replays, never independent observations.'
result['trials']=dict(duplicate_keys=0,scenario_paths=len(rows),negative=sum(r['net'] is not None and r['net']<0 for r in rows),
    unresolved_despite_100_closed=sum(r['n']>=100 and r['net'] is None for r in rows),flat=sum(r['net']==0 for r in rows))
result['cost_example']=[]
for tag,bp,fee in p['scenarios']:
    factor=(1-bp/10000)**2
    result['cost_example'].append(dict(scenario=tag,stake_micro=620000,
        flat_change_micro=score(620000,1,bp,fee),
        gross_price_rise_pct_to_cover_costs=round(100*((620000+2*fee)/(620000*factor)-1),8)))
print(json.dumps(result,indent=2))
