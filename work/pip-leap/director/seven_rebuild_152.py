"""Independent checks of released seven-asset calendar aggregates. No archive access."""
from pathlib import Path
from datetime import datetime, timedelta, timezone
from fractions import Fraction as F
from hashlib import sha256
from statistics import mean, median
from collections import Counter
import json
D = Path(__file__).resolve().parent.parent/'architecture'/'seven'
def get(n,h):
    raw=(D/(n+'.json')).read_bytes()
    assert sha256(raw).hexdigest()==h
    return json.loads(raw)
H='60e1c2ef0ba4f1adaaf164eda8d75ba42da6717ea71c0c78fd54acefe3f3b708'
C='4ba8115f80f00aec172190a17f8304d42ef58f6f30d4acc9e9ff1b956840aaf5'
S='71c27ba8a39df693268c64e7a6b6de8b3c2ae4da363562412cf462bc0be7da0f'
contract=get('Contract',H)
assert sha256((D/'Design.md').read_bytes()).hexdigest()==contract['terms']['files']['Design.md']
close=get('Close',C)
assert close['lock']==H
A=tuple('BNB BTC ETH SOL TAO XRP ZEC'.split())
start=datetime(2024,8,1,18,tzinfo=timezone.utc)
cut=start.replace(year=2025)
P=close['periods']
assert len(P)==729
rows=[]
def check(a,h):
    minq,mint,btc,span,rise={'TAO':(5000000,22000,9700,25,1100),'ZEC':(7500000,20000,9625,15,650)}.get(a,(25000000,50000,9600,14,600))
    o,u,l,c,v,q,t=h[a]
    assert all(type(x)is int and x>0 for x in h[a])
    assert l<=o<=u and l<=c<=u and l*v<=10**8*q<=u*v
    return all([10000*h['BTC'][3]>=btc*h['BTC'][0],100*(u-l)*v<=span*10**8*q,q>=minq*10**8,t>=mint,c>o,u>l,100*(c-l)>=55*(u-l),c*v>10**8*q,10000*(c-l)<=rise*l])
for i,d in enumerate(P):
    T=start+timedelta(days=i)
    assert T.timestamp()==d['t']
    h=d['h']
    f=d['f']
    assert set(A)==set(h)==set(f)
    rank=sorted(A,key=lambda a:(-F(h[a][3],h[a][0]),a))
    passed=[a for a in rank if check(a,h)]
    winner=passed[0] if passed else None
    assert winner==d['selection'] and rank[0]==d['unfiltered']
    for a,(entry,exit,early,stop) in f.items():
        assert min(entry,exit,early)>0
        if stop is None: assert early==exit
        else: assert type(stop)is int and 0<=stop<=23 and 100*early<=85*entry
        if i: assert entry==P[i-1]['f'][a][1]
    rows.append(dict(date=T.date().isoformat(),half=int(T>=cut),quarter=f'{T.year} Q{(T.month-1)//3+1}',s=winner,m=rank[0],f=f,passed=passed))
def rnd(x): return None if x is None else round(float(x),10)
def avg(xs):
    t=list(xs)
    return rnd(mean(t)) if t else None
def price(row,mode):
    cost=20 if mode=='clock' else int(mode)
    r={a:F((10000-cost)*f[1 if mode=='clock' else 2],100*f[0])-100 for a,f in row['f'].items()}
    s,m=row['s'],row['m']
    v=r.get(s,F(0))
    return dict(**row,value=v,top=r[m],peers=(sum(r.values())-v)/6,
                basket=sum(r.values())/7,stop=s is not None and mode!='clock' and row['f'][s][3] is not None)
def results(calendar):
    p=[r for r in calendar if r['s']]
    y=[r['value'] for r in p]
    d=[r['value']-r['top'] for r in p if r['s']!=r['m']]
    if not y:return {}
    return dict(scheduled=len(calendar),picked=len(p),positive=sum(v>0 for v in y),by_coin=dict(Counter(r['s'] for r in p)),
                cash_day_mean=rnd(sum(y)/len(calendar)),mean=avg(y),median=rnd(median(y)),
                cents=rnd(mean(y)*F(62,100)),less_best=rnd((sum(y)-max(y))/(len(y)-1)) if len(y)>1 else None,
                peers=avg(r['peers'] for r in p),strongest=avg(r['top'] for r in p),
                gap=avg(r['value']-r['peers'] for r in p),change=avg(r['value']-r['top'] for r in p),
                stopped=sum(r['stop'] for r in p),different=len(d),filtered_when_different=avg(d))
def group(calendar):
    return dict(all=results(calendar),halves=[results([r for r in calendar if r['half']==k]) for k in (0,1)],
                coins={a:results([r for r in calendar if r['s']==a]) for a in A if any(r['s']==a for r in calendar)},
                omitted={q:avg(r['value'] for r in calendar if r['s'] and r['quarter']!=q) for q in sorted({r['quarter'] for r in calendar})})
cases={m:[group([price(r,m) for r in rows[k::2]]) for k in (0,1)] for m in ['0','20','50','clock']}
def momentum(rows):
    def stats(a):
        return dict(n=len(a),mean=avg(r['top'] for r in a),
                    excess_vs_filtered=avg(r['top']-r['value'] for r in a))
    a=[price(r,'20') for r in rows]
    p=[r for r in a if r['s']]
    best=max(p,key=lambda r:r['value'])
    differences=[r for r in p if r['s']!=r['m']]
    best_delta=max(p,key=lambda r:r['top']-r['value'])
    return {'without_ZEC_either_side':stats([r for r in p if 'ZEC' not in (r['s'],r['m'])]),
            'without_ZEC_top_by_half':[stats([r for r in p if r['m']!='ZEC' and r['half']==i]) for i in (0,1)],
            'same_dates':stats(p),'only_when_different':stats(differences),
            'without_largest_difference':stats([r for r in p if r!=best_delta]),
            'unrestricted_all_dates':stats(a),
            'no_signal_dates':stats([r for r in a if not r['s']]),
            'without_top_ZEC_all_dates':stats([r for r in a if r['m']!='ZEC']),
            'split':[stats([r for r in p if r['half']==i]) for i in (0,1)],
            'without_top_dates_by_asset':{k:stats([r for r in p if r['m']!=k]) for k in A},
            'without_quarter':{q:stats([r for r in p if r['quarter']!=q]) for q in sorted({r['quarter'] for r in p})},
            'by_top_asset':{k:stats([r for r in p if r['m']==k]) for k in A},
            'without_filtered_ZEC':avg(r['value'] for r in p if r['s']!='ZEC'),
            'best_filtered':[best['date'],best['s'],rnd(best['value'])],
            'ZEC_dates':[r['date'] for r in p if r['s']=='ZEC'],
            'stopped':[[r['date'],r['s'],r['f'][r['s']],rnd(r['value'])] for r in p if r['stop']]}
panels=[momentum(rows[k::2]) for k in (0,1)]
def passed_checks():
    p,o=cases['20']
    return {'coverage':p['all']['picked']>=30 and all(a['picked']>=10 for a in p['halves']),
            'halves':all(min(a['mean'],a['gap'],a['change'])>0 for a in p['halves']),
            'stress':cases['50'][0]['all']['mean']>0,'best':p['all']['less_best']>0,
            'quarters':min(p['omitted'].values())>0,
            'alternate':min(o['all'][k] for k in ['mean','gap','change'])>0}
obs=get('Study',S)
assert obs['lock']==H and obs['source']==C
checked=0
def same(x,y,k=''):
    global checked
    if isinstance(x,dict):
        assert x.keys()==y.keys(),(k,x.keys(),y.keys())
        for key,val in x.items():same(val,y[key],k+'/'+str(key))
    elif isinstance(x,list):
        assert len(x)==len(y)
        for i,a in enumerate(x):same(a,y[i],k+str(i))
    else:
        checked+=1
        assert (abs(x-y)<1e-12 if isinstance(x,float) else x==y),(k,x,y)
flags=passed_checks()
same(dict(tests=flags,consistent=all(flags.values()),cases=cases),obs['summary'])
print(json.dumps(dict(cases_checked=checked,hashes=dict(contract=H,close=C,study=S),flags=flags,panels=panels,
                cases={m:[j['all'] for j in cases[m]] for m in cases},
                subgroups=[{a:j['coins'][a] for a in ['TAO','ZEC']} for j in cases['20']])))
