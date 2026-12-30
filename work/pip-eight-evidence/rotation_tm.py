"""Post-locked price-only diagnostics for first rotation entries. No price fills or account data."""
import machine,rotate as r,native as n,basket,spot
from native import S,H,T,D,ROOT,ok
from statistics import mean
def prepare(k):
    q={}
    for m in spot.months('2025-10','2026-11'):
        if (spot.FOLDER/f'{k}USDC-5m-{m}.zip').exists():
            q.update(basket.import_one(k,m,None))
    return q
def hist(q,open_t,span):
    sessions=[]
    sample_days=60 if span==6*H else 20
    for j in range(sample_days,0,-1):
        a=open_t-j*D if span==6*H else open_t-j*T-D
        if a+span>open_t-S:raise ValueError('future history')
        if any(t not in q for t in range(a-S,a+span,S)):continue
        sessions.append([tuple(v/q[t-S][3]for v in q[t][:4]) for t in range(a,a+span,S)])
    return sessions
def observed(q,stamp,span):
    if any(t not in q for t in range(stamp,stamp+span,S)):return None
    first=q[stamp][0]
    for j in range(stamp,stamp+span,S):
        if q[j][2]<=.85*first:return ('stop',-1)
        if q[j][1]>=1.20*first:return ('target',4/3)
    return ('time',(q[stamp+span-S][3]/first-1)/.15)
def history(samples):
    out=[]
    for h in samples:
        price=1.
        for a,hi,lo,c in h:
            if price*lo<=.85:
                out.append(('stop',-1.));break
            if price*hi>=1.2:
                out.append(('target',4/3));break
            price*=c
        else:out.append(('time',(price-1)/.15))
    return dict(n=len(out),targets=sum(x[0]=='target'for x in out),stops=sum(x[0]=='stop' for x in out),
          neither=sum(x[0]=='time'for x in out),avg=mean(x[1]for x in out)if out else None)
def calculate(tm,q,t,span):
    h=hist(q,t,span)
    if len(h)<20:return dict(n=len(h),reason='insufficient complete sequences')
    p=[[]]+[list(col)for col in zip(*h)]
    r=tm.simulate(p,100,85,120,0,span//S,replays=10_000,seed=19,window=0)
    r['until']=n.iso(t+span)[-5:]
    out={k:v for k,v in r.items()if k not in ('sample_paths','bands','hist')}
    out.update(verdict=tm.verdict(r),notes=tm.verdict_notes(r),n=len(h),truth=observed(q,t,span),history=history(h))
    return out
def run():
    r.verify()
    d=n.read('rotation-ab.json')
    mod=machine.engine()
    by={}
    for i,row in enumerate(d['table']):
        p=row['primary']
        if p['n']:
            a=p['trades'][0]
            by.setdefault((a['ticker'],a['buy']),[]).append(i)
    results=[]
    for (token,t),indexes in by.items():
        q=prepare(token)
        ok(q[t][0]==d['table'][indexes[0]]['primary']['trades'][0]['price'],'different open')
        case=dict(coin=token,t=t,rules=indexes)
        for hours in (72,6):
            v=calculate(mod,q,t,hours*H)
            case[str(hours)]=v
            print(token,n.iso(t),hours,v['n'],v.get('p_green'),flush=True)
        results.append(case)
    print(n.write('rotation-tm.json',dict(forecasts=results,seed=19,engine=n.sha(machine.MFILE.read_bytes()))))
if __name__=='__main__':run()
