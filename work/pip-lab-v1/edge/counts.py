"""PIP-50. Group and count public follow-up marks in memory. Never output individual events."""
import collections
import math
from fractions import Fraction as F
from statistics import median

REQUIRED=frozenset(['RUG_GUARD','MACRO_CHIEF','MIGRATION','LIQUIDITY_WARDEN','SNIPER_EXEC','POSITION_SIZER','EXIT_MANAGER'])
RISKS={'RUG_GUARD','MACRO_CHIEF'}
GROUPS=('strong','other','both_other')
WINDOWS={'primary':(900,1500),'secondary':(2700,3300)}
PRINCIPAL=620_000
CHARGES={'standard':(20,3100),'stress':(50,6200)}
def real(x):return type(x)in (int,float)and math.isfinite(x)
def exact(x):return F(str(x))
def above(mult,key):
    rate,fixed=CHARGES[key]
    return (PRINCIPAL * mult * (10000-rate)**2//100_000_000)>PRINCIPAL+2*fixed
def hurdle(key):
    rate,fixed=CHARGES[key]
    return F((PRINCIPAL+2*fixed+1)*100_000_000,PRINCIPAL*(10000-rate)**2)
def eligible(q):
    clock=all(real(q[k])and q[k]>0 for k in ('at','time','price'))
    return q['history'] is True and clock and 0<=exact(q['at'])-exact(q['time'])<=90
def strong(q):return REQUIRED<=q['yes']and len(q['yes'])>=7
def key(q):return (q['at'],q['cycle'],q['pool'])
def later(q,x):return q['cycle']>x['cycle']and q['time']>x['time']and q['at']>x['at']
def first(seq,x,origin,lo,hi):
    return next((q for q in seq if later(q,x)and lo<=exact(q['time'])-exact(origin)<=hi),None)
def marks(a,seq):
    b=first(seq,a,a['at'],60,480)
    results={'baseline':b is not None,'baseline_stamp':exact(b['time']) if b is not None else None}
    for label,(lo,hi)in WINDOWS.items():
        c=first(seq,b,b['time'],lo,hi)if b is not None else None
        results[label+'_stamp']=exact(c['time']) if c is not None else None
        results[label]=exact(c['price'])/exact(b['price'])if c is not None else None
    return results
def rate(a,b):return a/b if b else None
def midpoint(diffs):
    if not diffs:return None
    d=sorted(diffs)
    i=len(d)//2
    twice=d[i]+d[(len(d)-1)//2]
    if twice%2==0:return twice//2
    if abs(twice)<2**53:return twice/2
    return ('-'if twice<0 else '')+str(abs(twice)//2)+'.5'
def singles(rows):
    n=len(rows)
    nb=sum(x['baseline']for a,x in rows)
    out=dict(starts=n,baselines=nb,no_baseline=n-nb,ten_or_more=sum(len(a['yes'])>=10 for a,x in rows),
        all_eight=sum(REQUIRED|{'DEV_WATCHER'}<=a['yes']for a,x in rows),approved=sum(a['approved']for a,x in rows))
    for label in WINDOWS:
        ratio=[x[label]for a,x in rows if x[label]is not None]
        diffs=[(m-1)*1000000//1 for m in ratio]
        h=len(ratio)
        r=dict(priced=h,missing=n-h,missing_after_baseline=nb-h,priced_ratio=rate(h,n),
               up=sum(p>1 for p in ratio),down=sum(p<1 for p in ratio),equal=ratio.count(1),
               median_ppm=midpoint(diffs))
        for cost in CHARGES:
            cleared=sum(above(p,cost)for p in ratio)
            r[cost]=dict(cleared=cleared,priced_share=rate(cleared,h),low=rate(cleared,n),high=rate(cleared+n-h,n))
        out[label]=r
    return out
def mismatch(rows,k):
    stamp=k+'_stamp'
    diffs=[abs(x[stamp]-y[stamp])for x,y in rows if x[stamp]is not None and y[stamp]is not None]
    return dict(available=len(diffs),over_120=sum(d>120 for d in diffs),median_seconds=float(median(diffs))if diffs else None)
def pairs(rows):
    n=len(rows)
    out=dict(starts=n,baseline_gap=mismatch(rows,'baseline'),paired_baselines=sum(x['baseline']and y['baseline']for x,y in rows))
    for label in WINDOWS:
        values=[(x[label],y[label])for x,y in rows if x[label]is not None and y[label]is not None]
        h=len(values)
        w=sum(s>o for s,o in values);l=sum(s<o for s,o in values)
        out[label]=dict(end_gap=mismatch(rows,label),priced=h,priced_ratio=rate(h,n),missing=n-h,wins=w,ties=h-w-l,losses=l,
            low=rate(w,n),high=rate(w+n-h,n),losses_including_missing=l+n-h)
    return out
def analyse(rows,a,b):
    if b-a!=7200 or any(not a<=q['at']<b for q in rows):raise ValueError('window')
    snapshots=collections.defaultdict(dict)
    bad=set()
    initial=sorted([q for q in rows if eligible(q)],key=key)
    for q in initial:
        p=q['pool'];t=q['time'];x=exact(q['price'])
        if snapshots[p].setdefault(t,x)!=x:bad.add(p)
    before={};seats=collections.defaultdict(dict)
    for q in initial:
        if q['at']<a+3300:
            before.setdefault(q['pool'],q)
    for q in before.values():
        seats[q['cycle']].setdefault(strong(q),q['pool'])
    pre_matched=[d for d in seats.values()if len(d)==2]
    pre=dict(starts=len(before),strong=sum(strong(r)for r in before.values()),paired=len(pre_matched),
             paired_affected=sum(any(p in bad for p in d.values())for d in pre_matched))
    clean=[q for q in initial if q['pool']not in bad]
    times=[a]+[q['at']for q in clean]+[b]
    gap=math.ceil(max(y-x for x,y in zip(times,times[1:])))
    paths=collections.defaultdict(list)
    for q in clean:paths[q['pool']].append(q)
    anchors=sorted([seq[0]for seq in paths.values()if seq[0]['at']<a+3300],key=key)
    grouped={s:[]for s in GROUPS};cycles=collections.defaultdict(dict)
    for q in anchors:
        result=marks(q,paths[q['pool']])
        section='strong'if strong(q)else 'other'
        grouped[section].append((q,result))
        if section=='other'and RISKS<=q['yes']:grouped['both_other'].append((q,result))
        cycles[q['cycle']].setdefault(section,result)
    matched=[(v['strong'],v['other'])for v in cycles.values()if len(v)==2]
    later_strong=sum(any(strong(y)and y['at']<a+3300 and y['at']>x['at'] and y['cycle']>x['cycle']for y in paths[x['pool']])for x,z in grouped['other'])
    return dict(start=a,end=b,pre_conflict=pre,other_then_strong=later_strong,scanned=len(rows),history_missing=sum(not r['history']for r in rows),
        time_or_price=sum(r['history']for r in rows)-len(initial),conflicted_pools=len(bad),conflicted_rows=len(initial)-len(clean),
        eligible=len(clean),pools=len(paths),max_gap_seconds=gap,starts=len(anchors),paired=pairs(matched),
        **{k:singles(v)for k,v in grouped.items()})
def half(blocks):
    if len(blocks)!=5:raise ValueError('half')
    s=sum(x['strong']['starts']for x in blocks)
    n=sum(x['paired']['starts']for x in blocks)
    h=sum(x['strong']['primary']['priced']for x in blocks)
    p=sum(x['paired']['primary']['priced']for x in blocks)
    w=sum(x['paired']['primary']['wins']for x in blocks)
    t=sum(x['strong']['primary']['stress']['cleared']for x in blocks)
    checks=dict(strong_count=s>=50,pair_count=n>=30,strong_coverage=s>0 and 5*h>=4*s,pair_coverage=n>0 and 5*p>=4*n,
        above_stress=2*t>s,pair_wins=2*w>n,every_period=all(x['strong']['starts']for x in blocks),
        without_conflicts=all(x['conflicted_pools']==0 for x in blocks),timely=all(x['max_gap_seconds']<=180 for x in blocks),
        data_integrity=all(x['integrity']for x in blocks))
    return dict(strong=s,matched=n,priced_strong=h,priced_pairs=p,wins=w,stress=t,tests=checks,all_met=all(checks.values()))
