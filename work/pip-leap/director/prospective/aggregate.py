"""Stage-aware independent aggregation and adverse missingness checks."""
from collections import Counter,defaultdict
from functools import lru_cache
from math import fsum
from random import Random
from statistics import median
from rebuild import ARMS,demand

def avg(xs):
    a=list(xs)
    return fsum(a)/len(a) if a else None
def slots(rows,n,field='net'):
    by=[[] for _ in range(n)]
    for r in rows:
        if r['status']=='priced':
            demand(0<=r['slot']<n and r[field] is not None,'off-grid priced mark')
            by[r['slot']].append(r[field])
    return [avg(bucket) for bucket in by]
def kept(series):return [x for x in series if x is not None]
def rounded(x,digits=10):return None if x is None else round(x,digits)
def estimate(series):return rounded(avg(kept(series)))

@lru_cache(maxsize=2)
def draws(length):
    # Retain every sampled index, including empty blocks. Cache paths so all
    # contrasts see identical circular starts. The draw convention is public.
    demand(length in (3,6),'wrong block')
    rng=Random(55900+length)
    return [bytes(rng.randrange(60) for _ in range(60//length)) for _ in range(10000)]
def interval(series,length,symbols):
    if len(series)!=60 or len(kept(series))<20 or symbols<10:return None
    doubled=series+series
    stats=[]
    for i in range(60):
        values=kept(doubled[i:i+length])
        stats.append((fsum(values),len(values)))
    trial=[]
    for start in draws(length):
        amount=0.
        used=0
        for j in start:
            v,m=stats[j]
            amount+=v
            used+=m
        if used:trial.append(amount/used)
    if len(trial)<9900:return None
    trial.sort()
    k=len(trial)//40
    return dict(low=round(trial[k],9),high=round(trial[-k-1],9),valid=len(trial))
def missing(rows):
    grid=defaultdict(list)
    for r in rows:
        if r['status']!='no_peer':grid[r['slot']].append(r['net'])
    planned=list(grid.values())
    total=sum(map(len,planned))
    known=sum(len(kept(c)) for c in planned)
    if not known:return dict(planned=total,observed=0,weight=None,zero=None,scenarios=None)
    a=avg(fsum(kept(c))/len(c) for c in planned)
    b=avg((len(c)-len(kept(c)))/len(c) for c in planned)
    return dict(planned=total,observed=known,weight=rounded(b),zero=rounded(a),
                needed=rounded(-a/b) if b else None,
                scenarios={str(z):rounded(a+b*z) for z in (-5,-1,1,5)})
def describe(rows,n,arm,primary_base_count):
    priced=[r for r in rows if r['status']=='priced']
    z=slots(rows,n)
    names={r['asset'] for r in priced}
    bases={r['base'] for r in priced}
    available=kept(z)
    drop=max((j for j in range(n) if z[j] is not None),key=lambda j:(z[j],-j),default=-1)
    def leave(key,item):
        return estimate(slots([r for r in priced if r[key]!=item],n))
    by_name={s:leave('asset',s) for s in sorted(names)}
    by_base={s:leave('base',s) for s in sorted(bases)}
    support=missing(rows)
    values={k:estimate(slots(rows,n,k)) for k in ('net','gross','stress','drift','spread','fee')}
    if available:
        demand(abs(values['net']-values['drift']+values['spread']+values['fee'])<1e-8,'attribution')
        if support['weight']==0:demand(abs(support['zero']-values['net'])<1e-8,'complete-start weighting')
    truth=lambda k:dict(Counter(r[k] for r in rows))
    absent=dict(Counter(r['status'] for r in rows if r['status']!='priced'))
    d=dict(comparison=arm,selected=len(rows),peers=support['planned'],missing=absent,
           paired=len(priced),starts=len(available),empty=n-len(available),assets=len(names),symbols=sorted(names),
           self_draws=sum(r['self_draw'] for r in rows),priced_self_draws=sum(r['self_draw'] for r in priced),
           above=sum(r['net']>0 for r in priced),above_starts=sum(x>0 for x in available),
           net=values['net'],net_median=rounded(median(available)) if available else None,
           before=values['gross'],stress=values['stress'],drift=values['drift'],
           first=estimate(z[:30]),second=estimate(z[30:]),
           drop_best=estimate(v for j,v in enumerate(z) if j!=drop),remove_asset=by_name,
           wave3=interval(z,3,len(names)),wave6=interval(z,6,len(names)),
           purchase=truth('entry_gate'),resale=truth('resale_gate'),
           outcomes={str(j):rounded(v,11) for j,v in enumerate(z) if v is not None})
    # Published estimator counts whole ticker identities by arm. Include
    # stricter base-level support and the primary gate as separate fields.
    gap=dict(missing=support,elapsed=n,immature=60-n,assets_by_base=sorted(bases),
             primary_bases=primary_base_count,remove_base=by_base,
             spread_pp=values['spread'],allowance_pp=values['fee'],
             interval_supported_by_bases=bool(min(len(bases),primary_base_count)>=10 and d['wave3'] and d['wave6']))
    if arm in ('score10','score11','score12','cash') and values['gross'] is not None:
        growth=avg(kept(slots(rows,n,'gross')))
        gap['break_even_deduction_pct']=rounded(100*growth/(100+growth)) if growth>-100 else None
    return d,gap
def summarize(table,n):
    demand(type(n)==int and 1<=n<=60,'wrong prefix')
    cohorts=defaultdict(list)
    ids=set()
    for row in table:
        ident=(row['slot'],row['category'],row['comparison'])
        demand(row['comparison'] in ARMS and row['slot'] in range(n) and ident not in ids,'duplicate, off-grid or unknown arm')
        ids.add(ident)
        cohorts[row['comparison']].append(row)
    primary=len({x['base'] for x in cohorts['10vs9'] if x['status']=='priced'})
    main=[]
    diagnostics={}
    for k in ARMS:
        m,extra=describe(cohorts[k],n,k,primary)
        main.append(m)
        diagnostics[k]=extra
    return dict(slots=n,observations=2*n,compared=main,diagnostics=diagnostics)
def compare_stats(actual,claimed):
    # Check all summary fields computed by both implementations, including
    # identities and omitted-asset values. Small rounding differences matter.
    different=[]
    def same(a,b,path):
        if type(a) is dict and type(b) is dict:
            for key in set(a)|set(b):
                if key not in a or key not in b:different.append(path+'/'+str(key))
                else:same(a[key],b[key],path+'/'+str(key))
        elif type(a) in (int,float) and type(b) in (int,float):
            if abs(a-b)>1e-8:different.append(path)
        elif a!=b:different.append(path)
    for k in ('observations','slots','received','public_rows','seal'):
        if k in actual:same(actual[k],claimed.get(k),k)
    for obj in (actual,claimed):
        demand(len(obj['compared'])==len(ARMS) and {k['comparison'] for k in obj['compared']}==set(ARMS),'summary arms')
    for arm in ARMS:
        a,b=(next(x for x in obj['compared'] if x['comparison']==arm) for obj in (actual,claimed))
        same(a,b,arm)
    return sorted(different)
