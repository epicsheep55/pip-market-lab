"""All declared comparisons, reporting empty and unmatched slots explicitly."""
from compare import *
from statistics import median
import random
def avg(x):
    a=list(x)
    return round(mean(a),10) if a else None
def slots(rows,key):
    g=defaultdict(list)
    for row in rows:
        if row['status']=='priced':g[row['slot']].append(row[key])
    return {i:mean(v)for i,v in g.items()}
def interval(by,n,b,unique,ntrials=10000):
    if n!=60 or len(by)<20 or unique<10:return None
    z=[by.get(i)for i in range(n)]
    block=[]
    for i in range(n):
        non=[z[(i+j)%n]for j in range(b)if z[(i+j)%n]is not None]
        block.append((sum(non),len(non)))
    rnd=random.Random(55900+b)
    boot=[]
    for _ in range(ntrials):
        total=0;count=0
        for _ in range(n//b):
            a,c=block[rnd.randrange(n)];total+=a;count+=c
        if count:boot.append(total/count)
    if len(boot)<9900:return None
    boot.sort();x=int(len(boot)*.025)
    return {'low':round(boot[x],9),'high':round(boot[-x-1],9),'valid':len(boot)}
def assess(arm,ledger,n):
    rows=[z for z in ledger if z['comparison']==arm]
    priced=[z for z in rows if z['status']=='priced']
    by=slots(priced,'net')
    coin=Counter(z['asset']for z in priced)
    per_omit={}
    for key in sorted(coin):
        others=[p for p in priced if p['asset']!=key]
        per_omit[key]=avg(slots(others,'net').values())
    best=max(by,key=lambda i:(by[i],-i),default=None)
    return dict(comparison=arm,selected=len(rows),peers=sum(x['status']!='no_peer'for x in rows),
        missing=dict(Counter(x['status']for x in rows if x['status']!='priced')),paired=len(priced),
        starts=len(by),empty=n-len(by),assets=len(coin),symbols=sorted(coin),self_draws=sum(z['self_draw']for z in rows),
        priced_self_draws=sum(z['self_draw']for z in priced),above=sum(z['net']>0 for z in priced),above_starts=sum(x>0 for x in by.values()),
        net=avg(by.values()),net_median=round(median(by.values()),10)if by else None,
        before=avg(slots(priced,'gross').values()),stress=avg(slots(priced,'stress').values()),
        drift=avg(slots(priced,'drift').values()),first=avg(v for i,v in by.items()if i<30),second=avg(v for i,v in by.items()if i>=30),
        drop_best=avg(v for i,v in by.items()if i!=best),remove_asset=per_omit,
        wave3=interval(by,n,3,len(coin)),wave6=interval(by,n,6,len(coin)),
        purchase=dict(Counter(z['entry_gate']for z in rows)),resale=dict(Counter(z['resale_gate']for z in rows)),
        outcomes={str(j):round(x,11)for j,x in by.items()})
def results(n):
    ledger,trace,eligible,records=evidence(n)
    out={'slots':n,'observations':len(records),'received':sum(r['status']=='ready'for r in records),'public_rows':len(eligible),
        'seal':safety(),'compared':[assess(k,ledger,n)for k in ARM_KEYS]}
    return out,{'Results.json':(json.dumps(out,indent=2,sort_keys=True)+'\n').encode(),
                 'Matched.csv':export_csv(ledger),'Coverage.csv':export_csv(trace),
                 'Cleared.csv':export_csv(eligible),'Readings.csv':export_csv(records)}
if __name__=='__main__':
    n=int(sys.argv[1]);out,files=results(n)
    print('reads',out['received'],'of',out['observations'],'cleared',out['public_rows'])
    for a in out['compared']:
        print(a['comparison'],a['selected'],a['paired'],a['starts'],a['net'],a['stress'])
    if n==SLOTS:
        d=BASE/'final'
        d.mkdir(exist_ok=True)
        for file,raw in files.items():write(d/file,raw)
