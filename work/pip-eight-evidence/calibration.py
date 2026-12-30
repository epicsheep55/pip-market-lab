"""Time Machine price calibration using common dated outcomes only."""
from statistics import mean
from collections import Counter
from functools import lru_cache
import weekly,native as n,machine,math,sys,random,hashlib
from native import S,D,T,ROOT,ok
CATS=('target','stop','time')
def binary(prob,outcome):return (prob-int(bool(outcome)))**2
def summarize_one(prob,green,low,med,high,outcome):
    ok(0<low<=med<=high and abs(sum(prob)-1)<.0003 and min(prob)>=0,'distribution')
    mode,final=outcome
    score=sum(binary(p,k==mode)for p,k in zip(prob,CATS))
    outcome_green=mode=='target' or mode=='time'and final>1
    return dict(brier=score,stop=binary(prob[1],mode=='stop'),green=binary(green,outcome_green),
        p_stop=prob[1],p_green=green,coverage=int(low<=final<=high),width=high-low,mae=abs(med-final))
def result(q,a):
    if any(k not in q for k in range(a,a+T,S)):return None
    last=q[a+T-S][3]/q[a][0]
    return n.exit_at(q,a)[2],last
def study(p):
    weekly.plancheck()
    source=n.read('weekly-'+p+'.json')
    ok(p in ('early','recent') and source['period']==p,'calendar')
    q=weekly.data(p);tm=machine.engine()
    ending=lru_cache(None)(lambda t:result(q,t))
    rows=[]
    for r in source['forecasts']:
        t=r['t']
        z=dict(t=t);rows.append(z)
        if r['why']!='ok':z['missing']=r['why'];continue
        outcome=ending(t+S)
        if not outcome:z['missing']='unpriced';continue
        starts=weekly.blocks(q,t)
        ok(r['pool']==n.sha(n.dump(starts))and max(starts)+T<t,'prior block set')
        hist=[ending(a)for a in starts]
        counts=Counter(v[0]for v in hist)
        ok(len(hist)==r['n']and dict(counts)==r['prior']['exits'],'disjoint labels')
        prob=[counts[k]/len(hist)for k in CATS]
        rate=mean(int(k=='target'or k=='time'and x>1) for k,x in hist)
        tail=sorted(x for k,x in hist)
        full=summarize_one(prob,rate,*[tm.pct(tail,p)for p in (.05,.5,.95)],outcome)
        o=r['odds'];v=r['price']
        sims=summarize_one([o['p_target'],o['p_stop'],o['p_neither']],o['p_green'],
                    o['p5_close']/v,o['median_close']/v,o['p95_close']/v,outcome)
        z.update(label=outcome[0],ratio=outcome[1],model=sims,intact=full,diff=sims['brier']-full['brier'])
    return rows
def paired(z,rep=10000):
    size=len(z);rng=random.Random(19);bs=[]
    for _ in range(rep):
        ids=rng.choices(range(size),k=(size+3)//4)
        data=[z[(i+offset)%size]for i in ids for offset in range(4)][:size]
        x=[x for x in data if x is not None]
        if x:bs.append(sum(x)/len(x))
    bs.sort();return [bs[int(len(bs)*.025)],bs[math.ceil(len(bs)*.975)-1]]
def summarize(rows):
    clean=[r for r in rows if 'label'in r]
    ok(clean and all(b['t']-a['t']==7*D for a,b in zip(rows,rows[1:])),'calendar sequence')
    z=dict(n=len(clean),N=len(rows),missing=[n.iso(r['t'])for r in rows if r not in clean],
         counts=dict(Counter(v['label']for v in clean)),
         green=sum(r['label']=='target'or r['label']=='time'and r['ratio']>1 for r in clean),
         paired=paired([r.get('diff')for r in rows]),diff=mean(r['diff']for r in clean))
    for kind in ('model','intact'):z[kind]={k:mean(v[kind][k] for v in clean)for k in clean[0][kind]}
    return z
def run(p):
    seal=n.read('calibration-seal.json')
    ok(n.hashes(seal['files'])==seal['files'],'version mismatch')
    rows=study(p)
    a=summarize(rows)
    years={key:summarize([r for r in rows if n.iso(r['t'])[:4]==key])for key in sorted({n.iso(r['t'])[:4] for r in rows})}
    print(n.write('calibration-'+p+'.json',dict(rows=rows,stats=a,years=years)))
    print(p,a['n'],a['missing'],a['model']['brier'],a['intact']['brier'],a['paired'])
if __name__=='__main__':
    if sys.argv[1]=='seal':
        print(n.write('calibration-seal.json',dict(files=n.hashes(['weekly-lock.json','Calibration.md','calibration.py']))))
    else:run(sys.argv[1])

