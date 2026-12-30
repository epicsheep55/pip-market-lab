"""One historical Time Machine decision per Monday. No exchange or live access."""
from __future__ import annotations
from collections import Counter
from statistics import mean
from pathlib import Path
from datetime import datetime,timezone
import sys,math,json,time,random
import native as n,earlier as o,spot,machine
from native import S,H,D,CH,T,L,U,ROOT,ok,iso,stamp
CACHE=ROOT/'weekly-cache'
WEEKS=('Intersection','Time Machine only','Whole history only','Weekly baseline')
PERIODS=[str(y)for y in range(2021,2027)]+['early','recent']
FILL={'cap':n.Friction(),'lower':n.Friction(fee=21000),'worse':n.Friction(bps=85),'full':n.Friction(full=True)}
def plancheck():
    n.check_seal()
    s=n.read('weekly-prespec.json')
    ok(n.sha((ROOT/'weekly-prespec.json').read_bytes())=='5d4b547eeec1712e44dfb237260354a35ea60a0e721f6ba71efa2e5dcc23a5f3'
       and n.hashes(s['files'])==s['files'],'spec changed')
def calendar(p):
    if p=='early':return stamp('2021-01-01'),stamp('2025-01-01')
    if p=='recent':return stamp('2025-01-01'),stamp('2026-12-25')
    a=stamp(p+'-01-01')
    b=stamp(str(int(p)+1)+'-01-01')if p!='2026'else stamp('2026-12-25')
    return a,b
def data(which):
    if which=='early':return o.load()
    from tail import load_tail
    t={}
    for m in spot.months('2024-10','2026-11'):t.update(n.spool('SOLUSDC',m))
    t.update(load_tail())
    return t
def schedule(lo,hi):
    return [x for x in range(lo,hi-T-S+1,D)if datetime.fromtimestamp(x,timezone.utc).weekday()==0]
def blocks(q,t):
    a=t+S
    starts=[a-j*D for j in range(60,3,-1)]
    ok(min(starts)-S==t-60*D and max(starts)+T==t-D+S,'history cutoff')
    return [z for z in starts if all(u in q for u in range(z-S,z+T,S))]
def prices(q,z):
    return [tuple(v/q[t-S][3]for v in q[t][:4])for t in range(z,z+T,S)]
def decision(tm,q,t):
    if t-S not in q:return dict(t=t,why='missing mark')
    starts=blocks(q,t)
    if len(starts)<20:return dict(t=t,why='history',n=len(starts))
    past=[prices(q,m)for m in starts]
    p=[[]]+[list(col)for col in zip(*past)]
    original=q[t-S][3]
    stats=tm.simulate(p,original,original*.88,original*1.18,0,T//S,replays=10000,seed=19,window=0)
    stats['until']=iso(t+S+T)[-5:]
    values=[n.exit_at(q,m)for m in starts]
    gross=[v[1]/q[m][0]-1 for m,v in zip(starts,values)]
    # This statistic uses the skill's convention. The cash test below
    # independently uses observed lows for stops and capped recovery for targets.
    history=[-1 if v[2]=='stop' else 1.5 if v[2]=='target'else g/.12 for v,g in zip(values,gross)]
    detail={k:v for k,v in stats.items()if k not in ('sample_paths','hist','bands')}
    detail.update(verdict=tm.verdict(stats),notes=tm.verdict_notes(stats))
    return dict(t=t,why='ok',n=len(starts),price=original,pool=n.sha(n.dump(starts)),latest=starts[-1]+T,
        mc=stats['avg_R']*.12,history=mean(gross),prior=dict(exits=dict(Counter(v[2]for v in values)),avg_r=mean(history)),
        odds=detail)
def estimate(u,price,gain,cost):
    factor=(1-cost.bps/1e4)
    qty=math.floor(u/U*factor/price*L)
    after=price*(1+gain)
    output=math.floor(qty/L*after*factor*U)
    return (output*99//100-u)/U-cost.fee*(after+price)/L
def gate(choice,u,price,d,cost):
    g1=estimate(u,price,d['mc'],cost)
    g2=estimate(u,price,d['history'],cost)
    return (min(g1,g2)>0,g1>0,g2>0,True)[choice]
def observed(q,t):
    a=t+S;px=q[a][0]
    for moment in range(a,a+T,S):
        if moment not in q:return None
        _,h,l,c,_=q[moment]
        if l<=.88*px:return moment+S,l,'stop'
        if h>=1.18*px:return moment+S,min(c,px*1.18),'target'
    return a+T,c,'time'
def alternates(q,lo,hi):
    out=[[],[],[]]
    missing=0
    for t in range(lo,hi-T-S+1,CH):
        try:
            if q[t-S][4]<500:continue
            p=[q[t-j*CH-S][3]for j in range(120)]
            r1=p[0]/q[t-H-S][3]-1;day=p[0]/p[4]-1;six=p[0]/p[1]-1
        except KeyError:
            missing+=1;continue
        rule=(mean(p[:28])>mean(p)and day<0 and six>=.01,day<=-.07 and six>0,six<=-.05 and r1>0)
        for j,keep in enumerate(rule):
            if keep:out[j].append(dict(t=t,why='ok'))
    return out,missing
def wallet(q,forecasts,lo,hi,choice,fr):
    opening=q[lo][0]
    cash=initial=math.floor((8-.01*opening)*U+1e-7);gas=10_000_000
    pos=[];skipped=Counter();last=lo-1;unresolved=None;selected=[]
    for d in forecasts:
        t=d['t'];at=t+S
        if d['why']!='ok':skipped[d['why']]+=1;continue
        if t<=last:skipped['overlap']+=1;continue
        rate=q[t-S][3]
        pre,why=n.affordability(cash,gas,rate,fr.fee,full=fr.full)
        if not pre:skipped[why]+=1;continue
        if choice is not None and not gate(choice,pre,rate,d,fr):
            skipped['forecast']+=1;continue
        selected.append(t)
        if at not in q:skipped['entry missing']+=1;continue
        price=q[at][0]
        u,why=n.affordability(cash,gas,price,fr.fee,full=fr.full)
        if not u:skipped['changed '+why]+=1;continue
        lift=observed(q,t)
        if lift is None:
            unresolved=dict(at=at,cost=u);break
        end,exit,mode=lift
        ok(end<=hi and lo<=t<at<end,'holdout')
        buy=math.floor(u/U/price*(1-fr.bps/1e4)*L)
        receive=math.floor(buy/L*exit*(1-fr.bps/1e4)*U)
        fee=fr.fee*(price+exit)/L
        gain=(receive-u)/U-fee
        cash+=receive-u;gas-=2*fr.fee
        ok(0<=cash and 10**6<=gas,'gas')
        pos.append(dict(signal=t,buy=at,sell=end,entry=price,exit=exit,reason=mode,
            principal=u,qty=buy,returned=receive,fee=fee,net=gain,
            stress=(receive*99//100-u)/U-fee,cash_after=cash,gas_after=gas))
        last=end
    vals=[r['net']for r in pos];paid=sum(r['fee']for r in pos)
    ok(abs((cash-initial)/U-paid-sum(vals))<1e-8,'cash')
    final=q[hi-S][3]if hi-S in q else None
    return dict(n=len(vals),wins=sum(x>0 for x in vals),pre=(cash-initial)/U,fees=paid,cash=cash,gas=gas,
        against_idle=(cash-initial)/U+(gas-10**7)*final/L if final and not unresolved else None,
        net=sum(vals)if not unresolved else None,no_best=sum(vals)-max(vals,default=0)if not unresolved else None,
        stress=sum(r['stress']for r in pos)if not unresolved else None,
        cover=sum(1 for r in forecasts if r['why']=='ok'),counts=dict(skipped),selected=selected,closed=pos,
        interval=n.ci(pos,lo,hi)if not unresolved and fr==FILL['cap']else None,pending=unresolved)
def ledger(q,forecast,p):
    lo,hi=calendar(p);slots=schedule(lo,hi)
    proj=[forecast[t]for t in slots]
    alt,lost=alternates(q,lo,hi)
    reports=[]
    for name,ticks,i in [(k,proj,j)for j,k in enumerate(WEEKS)]+[(k,alt[j],None)for j,k in enumerate(n.RULES[:3])]:
        record={key:wallet(q,ticks,lo,hi,i,fr)for key,fr in FILL.items()}
        record['name']=name
        reports.append(record)
        v=record['cap']
        print(name,v['n'],round(v['net'],5)if v['net']is not None else 'unresolved',flush=True)
    return n.write('weekly-'+p+'.json',dict(period=p,start=lo,end=hi,slots=slots,forecasts=proj,rows=reports,missing_6h=lost))
def anchor():
    sources=['weekly.py','weekly-prespec.json','test_weekly.py','earlier.py','historical-index.json']
    plancheck()
    ok(not CACHE.exists(),'cache already started')
    print(n.write('weekly-lock.json',dict(files=n.hashes(sources),at=time.time())))
def run(which):
    ok(which in ('early','recent'),'unknown period')
    plancheck()
    lock=n.read('weekly-lock.json')
    ok(lock['files']==n.hashes(lock['files']),'model changed')
    tm=machine.engine();q=data(which);lo,hi=calendar(which)
    months=range(2021,2025)if which=='early'else range(2025,2027)
    directory=CACHE/which
    directory.mkdir(exist_ok=True,parents=True)
    current={};start=time.time()
    ident=n.sha(n.dump(lock))
    print('series',which,len(q),'weeks',len(schedule(lo,hi)),flush=True)
    for j,t in enumerate(schedule(lo,hi)):
        path=directory/(str(t)+'.json')
        # No market timestamp at or after the signal enters this signature.
        prior=n.sha(n.dump([[v,q.get(v)]for v in range(t-60*D,t,S)]))
        if path.exists():
            packet=json.loads(path.read_bytes())
            ok(packet['lock']==ident and packet['prior']==prior and packet['result']['t']==t,'changed prior')
            current[t]=packet['result']
        else:
            current[t]=decision(tm,q,t)
            n.write(str(path.relative_to(ROOT)),dict(result=current[t],lock=ident,prior=prior))
        if (j+1)%10==0 or j==0:print(which,j+1,iso(t),'prior',current[t].get('n',0),'elapsed',round(time.time()-start),flush=True)
    for y in months:print(y,ledger(q,current,str(y)),flush=True)
    print(which,ledger(q,current,which),flush=True)
if __name__=='__main__':
    if sys.argv[1]=='seal':anchor()
    else:run(sys.argv[1])