"""A set is feasible in the box when each member could finish above an outsider."""
from itertools import combinations
from rank import select,signals
from replay import RANGES,pack
from archive import D,check
from fractions import Fraction as Q

def explain(f):
    cs=set(f.bounds)
    need={c:{m for m in cs if f.bounds[m][0] > f.bounds[c][1]} for c in cs}
    # With ties counted permissively, all superior names must also be in the set.
    count=0
    targets=set()
    positive=sorted([c for c in cs if f.returns[c]>1],key=lambda c:(-f.returns[c],c))
    for group in combinations(sorted(cs),6):
        s=set(group)
        if all(need[c]<=s for c in s):
            count+=1
            targets.add(tuple(c for c in positive if c in s)[:3])
    check(count>=1,'no feasible top six')
    check((count==1)==f.certified,'box contradiction')
    check(select(f,'mid') in targets,'midpoint rank outside box')
    if f.certified:
        check(targets=={select(f,'liquid')},'certainty contradiction')
    return count,sorted(targets)

def bounds(panel):
    grid=signals(panel)
    traces=[]
    overview={}
    for clock,(start,last) in RANGES.items():
        dates=[]
        totals=dict(certain=0,ambiguous=0,robust_on_pause=0,unstable_on_pause=0,
                    robust_positive_on_pause=0,robust_empty_on_pause=0)
        for d in panel:
            if start<=d<=last-6*D and d.weekday()==0:
                f=grid(d)
                count,targets=explain(f)
                if f.certified:
                    totals['certain']+=1
                else:
                    totals['ambiguous']+=1
                    if len(targets)==1:
                        totals['robust_on_pause']+=1
                        totals['robust_positive_on_pause' if targets[0] else 'robust_empty_on_pause']+=1
                    else:
                        totals['unstable_on_pause']+=1
                traces.append((clock,d,d-2*D,int(f.certified),count,len(targets),
                           ' | '.join(' '.join(target) if target else '[]' for target in targets)))
        overview[clock]=totals
    return overview,pack('clock,day,cutoff,confirmed,groups,targets,possible',traces)
