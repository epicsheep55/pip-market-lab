"""Second capacity proof. Process individual binary decisions and certify a feasible witness."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from panel import D,HERE,SYMBOLS,WINDOWS,days,h,load,need,read,save
from fractions import Fraction
from bisect import bisect_left,bisect_right
from collections import Counter
import json

BOUNDS='5988ffc9f8eeb575685f8eceb2c80687963a99fdbc161e01cb7fe73fbfa734a6'

def jobs(px,start,end,rule):
    # Use gross ratios, including in the three-asset comparison.
    cal=list(days(start,end))
    review={}
    possible=[]
    for t in cal[:-6]:
        if t.isoweekday()!=1:
            continue
        ratios={k:Fraction(px[k][t-2*D].c,px[k][t-30*D].c) for k in SYMBOLS}
        ref=ratios['ETH']+ratios['BTC']+ratios['BNB']
        names=sorted(SYMBOLS,key=ratios.get,reverse=True)
        allowed={s for s in names if ratios[s]>1}
        breadth=len(allowed)
        if rule=='Relative':
            allowed={s for s in allowed if 3*ratios[s]>ref}
        if rule=='Keep':
            allowed.intersection_update(names[:5])
        review[t]=allowed
        if breadth>=6:
            possible.extend((t,s) for s in names[:3] if s in allowed)
    out=[]
    for t,s in possible:
        threshold=Fraction(px[s][t].o*17,20)
        exit_day=end-D
        early=False
        for d in days(t,end):
            if (d>t and d in review and s not in review[d]) or px[s][d].o<=threshold:
                exit_day=d
                early=True
                break
            if px[s][d].l<=threshold:
                exit_day=d
                break
        out.append((t,s,exit_day,early))
    return out

def solve(candidates):
    # Process each potential buy once. Future options are determined by the
    # next free slot indices and the set of incompatible same-name proposals.
    axis=[j[0] for j in candidates]
    names=[j[1] for j in candidates]
    memo={((),0):0}
    peak=0
    for i,(t,s,x,open_sale) in enumerate(candidates):
        release=(bisect_left if open_sale else bisect_right)(axis,x)
        need(release>i)
        conflict=sum(1<<j for j in range(i+1,bisect_right(axis,x)) if names[j]==s)
        nxt={}
        def record(state,witness):
            if state not in nxt or witness.bit_count()>nxt[state].bit_count():
                nxt[state]=witness
        step=1<<i
        for (release_at,barred),path in memo.items():
            free=tuple(j for j in release_at if j>i)
            future=barred&~step
            record((free,future),path)
            if len(free)<3 and barred&step==0:
                record((tuple(sorted((*free,release))),future|conflict),path|step)
        memo=nxt
        peak=max(peak,len(memo))
    best=max(memo.values(),key=int.bit_count)
    chosen=[c for i,c in enumerate(candidates) if best>>i&1]
    for d in set(axis):
        live=[(s,x,early) for t,s,x,early in chosen if t<=d<=x]
        need(len({s for s,_,_ in live})==len(live),'twice on a date')
        need(sum((x!=d or not early) for _,x,early in live)<=3,'too many lots')
    need(len(chosen)==best.bit_count())
    return dict(max_sales=len(chosen),candidates=len(candidates),peak_states=peak,
                certificate=[(str(t),s,str(x),'open' if early else 'later') for t,s,x,early in chosen])

def check():
    px,_=load()
    proof=json.loads(read(HERE/'Bounds.json',BOUNDS))
    answer=dict(method=h(HERE/'constraint.py'),bounds=BOUNDS,results={})
    for key,earlier in proof['capacity'].items():
        window,rule=key.split('/')
        candidates=jobs(px,*WINDOWS[window],rule)
        solved=solve(candidates)
        need(solved['max_sales']==earlier['max_sales'] and solved['candidates']==earlier['qualified_ticker_dates'])
        answer['results'][key]=solved
    return answer

if __name__=='__main__':
    x=check()
    print(save('Witness.json',x))
    for k,v in x['results'].items():
        print(k,v['max_sales'],v['peak_states'])
