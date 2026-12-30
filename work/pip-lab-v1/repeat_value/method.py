"""Count additional comparable endpoints. No file, service, app or account access."""
from fractions import Fraction
from collections import Counter
import itertools
NAMES='pools approvals repeated groups short first_exact first_over eligible new_later new_short over_later over_short shared_only still_missing'.split()
def need(c):
    if not c:raise ValueError('invalid evidence')
def blank():return dict.fromkeys(NAMES,0)
def check(r):
    need(set(r)==set(NAMES)and all(type(x)is int and x>=0 for x in r.values()))
    need(r['pools']+r['repeated']<=r['approvals'] and r['pools']>=r['repeated'])
    need(r['pools']<=r['groups'] and r['groups']+r['short']==r['approvals'])
    need(r['first_over']<=r['first_exact']<=r['pools'])
    need(r['repeated']>=r['eligible']and r['eligible']+r['first_exact']<=r['pools'])
    need(r['eligible']==sum(r[k]for k in ('shared_only','still_missing','new_later','new_short')))
    need(r['over_later']<=r['new_later']<=r['groups']-r['pools'] and r['over_short']<=r['new_short']<=r['short'])
def merge(dst,row):
    for k in NAMES:dst[k]+=row[k]
def one(pool,high):
    need(type(pool)is list and len(pool)>0)
    counts=Counter(pools=1,approvals=len(pool),repeated=int(len(pool)>1))
    seen=set();starts=[];known=[]
    previous=None
    for i,(ts,cycle,end,cash)in enumerate(pool):
        need(type(ts)is Fraction and 0<=ts<10800 and type(cycle)is int and cycle>0)
        need(previous is None or (ts>previous[0]and cycle>previous[1]))
        previous=ts,cycle
        need(cash in ('over','low','unknown'))
        if end is None:need(cash=='unknown')
        else:need(type(end)is Fraction and (900 if high==1800 else 2700)<=end-ts<=high)
        if not starts or ts-starts[-1]>120:
            starts.append(ts)
            kind='later'if i else 'first'
        else:kind='short'
        if cash!='unknown':
            known.append((i,kind,end in seen,cash))
        if end is not None:seen.add(end)
    counts.update(groups=len(starts),short=len(pool)-len(starts))
    if known and known[0][0]==0:
        counts.update(first_exact=1,first_over=int(known[0][3]=='over'))
    elif len(pool)>1:
        counts['eligible']=1
        fresh=next((v for v in known if not v[2]),None)
        if fresh:
            kind=fresh[1]
            counts['new_'+kind]=1
            counts['over_'+kind]=int(fresh[3]=='over')
        else:counts['shared_only'if known else 'still_missing']=1
    result={k:counts[k] for k in NAMES}
    check(result)
    return result
def totals(pools,high):
    need(type(high)is int and high in (1800,3300))
    out={'all':blank(),'interior':blank()}
    for pool in pools:
        row=one(pool,high);merge(out['all'],row)
        if pool[0][0]>=120 and pool[-1][0]<min(10680,10800-high):merge(out['interior'],row)
    for v in out.values():check(v)
    return out
def controls(external):
    cases=0
    def view(pools,hi):
        nonlocal cases
        a=totals(pools,hi)
        b=external(pools,hi)
        need(a==b)
        cases+=1
        return a
    for hi in (1800,3300):
        lo=900 if hi==1800 else 2700
        def one_path(times,values,shared):
            common=max(times)+lo
            return [(Fraction(t),i+1,Fraction(common if share else t+lo)if share is not None else None,v)
                    for i,(t,v,share)in enumerate(zip(times,values,shared,strict=True))]
        need(view([],hi)['all']==blank())
        ux='unknown';win='over';low='low'
        chain=one_path([120,240,241,361],[ux,ux,low,win],[None,False,False,False])
        first=one_path([120,240],[low,win],[False,False])
        same=one_path([120,240],[ux,win],[True,True])
        cold=one_path([0,120],[ux,ux],[True,True])
        near=one_path([10800-hi-1,10800-hi],[ux,low],[None,False])
        v=view([chain,first,same,cold,near],hi)
        a=v['all']
        need(a['eligible']==4 and a['first_exact']==1 and a['first_over']==0 and a['shared_only']==a['still_missing']==1)
        need(a['new_later']==a['new_short']==1 and not a['over_later'] and not a['over_short'])
        need(v['interior']['pools']==3 and v['interior']['groups']==4)
        for offset in [Fraction(0),Fraction(119999,1000),Fraction(120),Fraction(10800-hi-241)]:
            for gap in [Fraction(119999,1000),Fraction(120),Fraction(120001,1000)]:
                times=[offset,offset+gap,offset+241]
                for money in itertools.product((ux,low,win),repeat=3):
                    for shared in itertools.product((False,True),repeat=3):
                        view([one_path(times,money,shared)],hi)
        for bad in [[],first[:1]*2,first[::-1],[(Fraction(700),1,None,win)],[(Fraction(111),1,Fraction(111+lo-1),low)]]:
            for f in [totals,external]:
                try:f([bad],hi)
                except (TypeError,ValueError,AssertionError):continue
                raise ValueError('invalid control accepted')
    return cases
