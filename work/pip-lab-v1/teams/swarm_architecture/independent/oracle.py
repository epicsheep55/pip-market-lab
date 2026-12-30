"""Independent finite-batch reference for the PIP-234 protocol. No dependency on scanner code."""
from fractions import Fraction
from itertools import groupby
from collections import Counter
from string import ascii_letters,digits
from supplement import *

ALLOWED=frozenset(ascii_letters+digits+':_./-')
def ident(s):
    return type(s) is str and 1<=len(s)<=96 and set(s)<=ALLOWED
def valid(v,hi=MAX,lo=1):
    return type(v) is int and lo<=v<=hi
def whole(row):
    return tuple((type(x),x) for x in row)
def choose(case):
    for x,h,l in ((case.now,UTC_MAX,1),(case.ticket,MAX,1),(case.capacity,CAP,0),(case.turn,CAP,0),
                  (len(case.rows),100000,0)):
        if not valid(x,h,l):raise ValueError('settings')
    for k,v in (case.last or {}).items():
        if not ident(k) or not valid(v,UTC_MAX):raise ValueError('last')
    for k,(slots,pause,denial) in case.providers.items():
        if not (ident(k) and valid(slots,CAP,0) and valid(pause,UTC_MAX,0) and type(denial) is bool):
            raise ValueError('provider')
    rejects=Counter()
    fresh=[]
    for row in case.rows:
        venue,pair,stamp=row[:3]
        if not (ident(venue) and ident(pair)):
            rejects['identity']+=1
        elif venue not in case.providers:
            rejects['source']+=1
        else:
            count,resume,deny=case.providers[venue]
            if deny or resume>case.now or not count:
                rejects['paused']+=1
            elif not valid(stamp,UTC_MAX) or stamp>case.now or stamp+60<case.now:
                rejects['time']+=1
            else:
                fresh.append(row)
    counts=dict(input=len(case.rows),fresh=len(fresh),pairs=0,eligible=0,assets=0,waiting=0,selected=0)
    # Sort chronologically before any financial check, collect exactly the latest time.
    candidate=[]
    for key,items in groupby(sorted(fresh,key=lambda r:r[:3]),key=lambda r:r[:2]):
        counts['pairs']+=1
        dates=[list(vals)for _,vals in groupby(items,key=lambda r:r[2])]
        rejects['older']+=sum(map(len,dates[:-1]))
        latest=dates[-1]
        if any(whole(x)!=whole(latest[0]) for x in latest):
            rejects['conflict']+=len(latest)
            continue
        rejects['duplicate']+=len(latest)-1
        v,p,t,b,a,bq,sq,vol=latest[0]
        asset,group,currency,minimum,yes=case.catalog.get(key,('','','',0,False))
        if not (ident(asset) and ident(group) and type(currency)is str and currency in ('USDT','USDC','USD')
                and valid(minimum) and yes is True):
            rejects['catalog']+=1
        elif not all(valid(x) for x in (b,a,bq,sq,vol)):
            rejects['amounts']+=1
        elif b>=a:
            rejects['cross']+=1
        # (a-b)/(a+b)<=1/1000 is equivalent to a/b<=1001/999.
        elif Fraction(a,b)>Fraction(1001,999):
            rejects['spread']+=1
        elif vol<VOL:
            rejects['turnover']+=1
        elif minimum>case.ticket:
            rejects['minimum']+=1
        elif bq<case.ticket or sq<case.ticket:
            rejects['depth']+=1
        else:
            candidate.append((asset,group,(Fraction(a,b),-min(bq,sq),-vol,v,p),t))
    counts['eligible']=len(candidate)
    queue={}
    for token,items in groupby(sorted(candidate),key=lambda q:q[0]):
        claims=list(items)
        if len({g for _,g,_,_ in claims})!=1:
            rejects['classification']+=len(claims)
            continue
        counts['assets']+=1
        rejects['alias']+=len(claims)-1
        if token in (case.last or {}) and case.last[token]+300>case.now:
            rejects['cooldown']+=1
            continue
        counts['waiting']+=1
        asset,group,rank,t=claims[0]
        v,p=rank[-2:]
        queue.setdefault(group,[]).append((rank,asset,v,p,t))
    groups=sorted(queue)
    used={v:0 for v in case.providers}
    for group in groups:queue[group].sort(reverse=True)
    output=[]
    # Each visit processes a group until an admission or exhaustion, then moves on.
    cursor=case.turn
    n=sum(map(len,queue.values()))
    while n and len(output)<case.capacity:
        group=groups[cursor%len(groups)]
        cursor+=1
        while queue[group]:
            _,asset,v,p,t=queue[group].pop()
            n-=1
            if used[v]==case.providers[v][0]:
                rejects['budget']+=1
                continue
            used[v]+=1
            output.append(dict(venue=v,pair=p,asset=asset,group=group,at=t))
            break
    rejects['capacity']+=n
    counts['selected']=len(output)
    assert sum(rejects.values())+len(output)==len(case.rows)
    return dict(research_only=True,counts=counts,rejects=dict(+rejects),used=used,shortlist=output)
def checks():
    names=set()
    sample=[]
    for case in (*all_cases(),*extra()):
        assert case.tag not in names
        names.add(case.tag)
        e=choose(case)
        if case.expect is not None:
            pairs=tuple((r['venue'],r['pair'])for r in e['shortlist'])
            assert case.expect==pairs,(case.tag,case.expect,pairs)
        sample.append((case,e))
    for case in bad():
        assert case.tag not in names
        names.add(case.tag)
        try:choose(case)
        except ValueError:sample.append((case,'ValueError'))
        else:raise AssertionError(case.tag)
    return sample
if __name__=='__main__':
    s=checks()
    print(len(s),'cases',sum(x.expect is not None and y!='ValueError'for x,y in s),'hand checks')
    print(sorted({k for _,o in s if type(o)is dict for k in o['rejects']}))
