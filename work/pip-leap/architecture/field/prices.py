"""Reconcile the published Jupiter price arithmetic using only non-account quote fields."""
from fractions import Fraction as F
from statistics import mean,median
from math import isfinite

NAMES='RAY JUP PYTH JUP RAY PYTH PYTH RAY JUP PYTH JUP RAY'.split()
START=1798398000
AMOUNT=620000
RATES=(50000,5000)
DEPOSITS=(0,767350,1521825,754475,1508950)
UNIT=F(6129,100000)
FIELDS=('lot','first','last','initial_stated','later_stated')
def ok(p,why='quote summary'):
    if not p:raise ValueError(why)
def positive(v):return type(v)is int and 0<v<2**64
def number(v):return type(v) in (int,float) and isfinite(v)
def at(i):
    return START+(i//2*180+i%2*80)*60
def stats(data):
    values=[F(v) for v in data if v is not None]
    n=len(values)
    avg=str(mean(values)) if n else None
    removed=str((sum(values)-max(values))/(n-1)) if n>=2 else None
    return dict(n=n,positive=sum(v>0 for v in values),mean=avg,median=str(median(values))if n else None,without_best=removed)
def scenario(x,fee,d):
    gas=fee*UNIT
    hold=d*UNIT
    exit_max=50000*UNIT
    minimum=x['first']
    base=AMOUNT+hold+gas
    gap=stop=bounds=None
    floor=420000+5050000*UNIT<=820000 and AMOUNT>=420000 and base<=820000
    if minimum is not None:
        gap=minimum>=F(19,20)*AMOUNT+exit_max+gas
        stop=min(minimum,AMOUNT*F(97,100))>exit_max+F(17,20)*base
        bounds=gap and stop and floor
    def cash(key):
        v=x[key]
        return None if v is None else str((v-AMOUNT-hold-2*gas)/10000)
    return dict(fee=fee,storage=d,base_ok=floor,needed=(AMOUNT+hold+2*gas)//1+1,
        deposit_cents=str(hold/10000),both_fees_cents=str(gas/5000),gap=gap,stop=stop,bounds=bounds,
        now_cents=cash('first'),later_cents=cash('last'),
        stated_now_cents=cash('initial_stated'),stated_later_cents=cash('later_stated'))

def row(i,x):
    ok(x['index']==i and x['block']==i//2 and x['asset']==NAMES[i],'coin')
    windows=[at(i)+43*60,at(i)+63*60]
    ok(x['planned']==windows and all(x[k]is None or positive(x[k])for k in FIELDS),'quantity')
    ok(x['lot'] is not None or x['first'] is x['last'] is None)
    for j,(k,stamp,ticket) in enumerate([('first','first_end','initial_stated'),('last','last_end','later_stated')]):
        if x[k]is None:
            ok(x[stamp]is None and x[ticket]is None)
        else:
            ok(number(x[stamp])and windows[j]<=x[stamp]<windows[j]+120 and positive(x[ticket]),'sale clock')
            ok(0<x[k]<=x[ticket] and 400*x[k]>=397*x[ticket] and abs(5000*x[k]-4963*x[ticket])<=5000,'sale threshold')
    for tag,limit in [('open',2),('later',1)]:
        r=x[tag]
        ok(type(r['requests'])is int and 0<=r['requests']<=limit)
        ok(len(r['measured'])==len(r['impacts'])<=r['requests'])
        ok(len(r['reason'])<=64 and r['status'] in ('missing','closed','halted'))
        actions=['buy','initial'] if tag=='open' else ['later']
        ok(r['measured']==actions[:len(r['impacts'])],'action order')
        for label,k in zip(actions,['lot','first']if tag=='open'else['last']):
            idx=actions.index(label)
            present=idx<len(r['impacts'])
            if present:ok(abs(F(r['impacts'][idx]))<=100,'impact value')
            eligible=r['status']!='halted' and present and abs(F(r['impacts'][idx]))<=1
            ok((x[k] is not None)==eligible,'impact and quote support')
    if x['lot']is not None:ok(x['open']['requests']>=1)
    if x['first']is not None:ok(x['open']['requests']==2)
    if x['last']is not None:ok(x['later']['requests']==1)
    span=None if x['first']is None or x['last']is None else x['last_end']-x['first_end']
    paired=span is not None and 1080<=span<=1320
    ok(x['paired']is paired and x['gap_seconds']==span)
    for a,b,diff in [('first','last','change'),('initial_stated','later_stated','stated_change')]:
        diff_value=str(F((x[b]-x[a])*100,AMOUNT)) if paired else None
        ok(x[diff]==diff_value)
    public=x['public']
    ok(public['pair']==NAMES[i]+'USDT' and (public['both']is None or type(public['both'])is bool))
    for k in ('entry','decision'):
        r=public[k]
        if r is None:continue
        ok(all(type(r[v]) is int and 0<=r[v]<=12 for v in ('yes','wait')))
        ok(r['yes']+r['wait']<=12 and type(r['clear'])is bool and type(r['passed'])is bool)
        ok(r['passed']==(r['clear'] and r['yes']>=10 and r['wait']==0),'vote')
    if public['both']is not None:
        a=public['decision'];b=public['entry']
        ok(a and b and b['at']>a['at'] and public['both']==(a['passed']and b['passed']),'two visits')
    expected=[scenario(x,fee,d) for fee in RATES for d in DEPOSITS]
    ok(expected==x['scenarios'],'cost accounting')
    return expected
def audit(doc):
    z=doc['summary']
    n=doc['through'];rows=doc['rows']
    ok(type(n)is int and 1<=n<=12 and n==len(rows)==z['closed']and z['planned']==12)
    cases=[row(i,x)for i,x in enumerate(rows)]
    ok(sum(x[s]['requests']for x in rows for s in ['open','later'])==z['requests']<=3*n)
    ok(z['complete']==sum(x['paired']for x in rows))
    ok(z['public_known']==sum(r['public']['both']is not None for r in rows))
    ok(z['public_both']==sum(r['public']['both'] is True for r in rows))
    for k,f in [('lot','lots'),('first','immediate'),('last','later')]:
        ok(z[f]==sum(x[k]is not None for x in rows))
    for key,tag in [('later_coverage','last'),('paired_coverage','paired')]:
        keep=[x for x in rows if x[tag]]
        ok(z[key]['blocks']==[sum(t['block']==i for t in keep)for i in range(6)])
        ok(z[key]['assets']=={asset:sum(t['asset']==asset for t in keep)for asset in set(NAMES)})
    ok(z['timing']==stats(x['change'] for x in rows)and z['stated_timing']==stats(x['stated_change']for x in rows))
    ok(len(z['cases'])==10)
    for j,r in enumerate(z['cases']):
        a=[s[j]for s in cases]
        ok((r['fee'],r['storage'],r['locked'],r['fees'],r['needed'])==(a[0]['fee'],a[0]['storage'],a[0]['deposit_cents'],a[0]['both_fees_cents'],a[0]['needed']))
        ok(r['bound_clear']==sum(x['bounds']is True for x in a))
        for key,value in [('now','now_cents'),('later','later_cents'),('stated','stated_later_cents')]:
            ok(r[key]==stats(o[value] for o in a),'mean')
        ok(r['paired_only']==stats(t['later_cents']for t,x in zip(a,rows)if x['paired']))
        ok(r['within_bounds']==stats(t['later_cents']for t in a if t['bounds']))
    return n
