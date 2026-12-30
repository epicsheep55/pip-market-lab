"""Schedule-locked coverage audit. Prices checked only for algebra and minimum fields."""
from support18 import read,margins
from fractions import Fraction as F
from collections import Counter
from itertools import product,combinations
from math import prod

K=(5,2,3,4,3,2,4,1,4,2,4,3,2,3,0,2,0,1)
R=(4,2,2,3,2,2,0,1,0,0)

def keys(docs):
    margins(docs)
    rows=[r for r in docs['public']['records'] if r['comparison']=='cash']
    assert len(rows)==45 and len({(r['slot'],r['category'])for r in rows})==45
    assert all(r['status']=='priced' and r['entry_gate']=='too_high' and r['minimum']==5
               and r['quote']=='USDT' and r['asset'].endswith('USDT') and r['yes']>=10 for r in rows)
    assert max(abs(F(str(x['net']))-(F(499,5)*F(str(x['later_bid']))/F(str(x['ask']))-100))
               for x in rows)<F(1,10**9)
    freq=Counter(r['asset']for r in rows)
    assert sorted(freq.values())==[1,1,1,2,3,3,3,4,6,8,13]
    groups=[{r['asset']for r in rows if r['slot']==i}for i in range(18)]
    assert tuple(map(len,groups))==K
    assert tuple(len(groups[i]&(groups[i-1]|groups[i-2]))for i in range(8,18))==R
    defs={}
    for r in sorted(rows,key=lambda r:(r['slot'],r['category'])):
        defs.setdefault(r['asset'],chr(65+len(defs)))
    return [{defs[v]for v in row}for row in groups]

def history(groups,direction):
    assert groups[8].intersection(groups[6])>=set('A') and 'A'not in groups[7]
    assert 'A'in groups[10] and 'A'not in groups[9]
    costs=Counter()
    static=[]
    muted=[]
    selections=[]
    for i,now in enumerate(groups[8:],8):
        if not now:continue
        earlier=groups[i-1]|groups[i-2]
        marks={}
        for k in sorted(now):
            rate=F(-2)+(direction if k=='A'and i==8 else -direction if k=='A'and i==10 else 0)
            costs[k,k in earlier,rate]+=1
            marks[k]=rate
        m=len(now)
        active=[v for k,v in marks.items()if k not in earlier]
        static.append(sum(marks.values())/m)
        muted.append(sum(active,F(0))/m)
        selections.append([sum(draw,F(0))/m for draw in combinations(marks.values(),len(active))])
    assert prod(map(len,selections))==36
    controls=Counter(sum(draw)/8 for draw in product(*selections))
    average=sum(k*v for k,v in controls.items())/36
    return dict(mean=sum(static)/8,skipped=sum(muted)/8,effect=sum(muted)/8-average,
                histogram=costs,calendar=Counter(static),counts=controls)

def check():
    groups=keys(read())
    a,b=history(groups,1),history(groups,-1)
    assert all(a[k]==b[k]for k in ('histogram','calendar','mean','skipped'))
    assert a['mean']==-2 and a['skipped']==F(-7,12)
    assert a['effect']==-b['effect'] and abs(a['effect'])==F(1,64)
    mixed=[i for i,(k,r) in enumerate(zip(K[8:],R),9)if 0<r<k]
    assert mixed==[11,14,16]
    weight=sum(F(r,k)for k,r in zip(K[8:],R)if k)/8
    assert weight==F(17,24)
    return dict(priced=45,unique_assets=11,all_usdt=True,
        informative_starts=mixed,combinations=36,skipped_weight=str(weight),
        hypothetical_centered=[str(a['effect']),str(b['effect'])])

if __name__=='__main__':print(check())
