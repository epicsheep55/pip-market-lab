"""PIP-82 design counterexamples using invented times and amounts exclusively."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
HERE=Path(__file__).resolve().parent
draft='0b5f6894ffda02c56db71c782247a9024f9e7edac92e10151816feeb3cb03c11'
short=(900,1800)
long=(2700,3300)
def first(at,reviews,bounds):
    legal=[t for t,value in reviews if bounds[0]<=t-at<=bounds[1]]
    if not legal:return None
    t=min(legal)
    values=[value for u,value in reviews if u==t]
    if len(values)!=1 or values[0] is None:return None
    return t,values[0]
checks=[]
def check(label,value):
    assert value,label
    checks.append(label)
# Pool A has ten approved reviews at minutes 0..9 and one later review at 24.
# Pool B has one approved review at minute 0 and one later review at 24.
entries=[(0,60*k)for k in range(10)]+[(1,0)]
reviews={0:[(60*k,100)for k in range(10)]+[(1440,101)],1:[(0,100),(1440,99)]}
matches=[(s,t,*first(t,reviews[s],short))for s,t in entries]
reuse=Counter((s,u)for s,t,u,v in matches)
check('Ten gains share one endpoint',sum(v>100 for s,t,u,v in matches)==10 and max(reuse.values())==10)
check('Only two matched pool-endpoint pairs',len(reuse)==2)
check('One of two first reviews gained',sum(v>100 for s,t,u,v in matches if t==0)==1)
check('Nine of nine repeats gained',sum(v>100 for s,t,u,v in matches if t>0)==9)
check('Same endpoint can cross period boundary',first(-60,[(60,100),(1200,101)],short)==first(60,[(1200,101)],short)==(1200,101))
check('Same endpoint can serve both horizons',first(0,[(1800,100),(3000,101)],long)==first(1800,[(3000,101)],short)==(3000,101))
check('A missing first mark cannot be repaired by a later one',first(0,[(900,None),(960,101)],short) is None)
check('A tied first mark cannot be repaired by a later one',first(0,[(900,101),(900,102),(960,103)],short) is None)
check('Absent endpoint remains missing',first(0,[(899,101),(1801,102)],short) is None)
for window in short,long:
    for edge in window:
        check(f'Inclusive decision boundary at {edge}',first(0,[(edge,101)],window)==(edge,101))
    check(f'Fresh mark may precede the {window[0]} second lower bound',window[0]-90>0 and window[0]-90<window[0])
def category(units_in,units_out,declared,input_match,opening_pass,margin):
    if units_out!=units_in or not declared or not input_match or not opening_pass or margin is None:
        return 'unknown_or_ineligible'
    return 'positive' if margin>0 else 'nonpositive'
examples=[
    (100,100,True,True,True,1),
    (100,100,True,True,True,0),
    (100,100,True,True,True,-1),
    (100,99,True,True,True,10000),
    (100,101,True,True,True,10000),
    (100,100,False,True,True,10000),
    (100,100,True,False,True,10000),
    (100,100,True,True,False,10000),
    (100,100,True,True,True,None)]
partition=Counter(category(*z)for z in examples)
check('Only exact eligible positive margins count',partition=={'positive':1,'nonpositive':2,'unknown_or_ineligible':6})
check('Gain partition conserves all rows',sum(partition.values())==len(examples))
check('Positive partial remains separate',category(*examples[3])=='unknown_or_ineligible')
check('Equality does not cover fees',category(*examples[1])=='nonpositive')
# Hypothetical arithmetic only. These observations are never used to infer quotes.
check('At 82 cents a perfectly tracked 0.7% rise cannot cover two minimum fees',820000*7-6000*1000==-260000)
check('At 80 cents this illustrative deficit is 400 microdollars',800000*7-6000*1000==-400000)
check('Exact positive chart threshold included',1000*(1007-1000)>=7*1000)
check('One tick below threshold excluded',1000*(1006999-1000000)<7*1000000)
report={'scope':'Design critique only. All examples are synthetic. No implementation, observation or account was read.',
        'draft_sha256':draft,'synthetic_checks':len(checks),'checks':checks,
        'approval_rows':len(entries),'gainers':10,'distinct_endpoints':len(reuse),'max_reuse':max(reuse.values()),
        'first_review_gainers':1,'first_review_count':2,'repeat_gainers':9,'repeat_count':9,
        'gain_group_illustration':dict(partition),'script_sha256':sha256(Path(__file__).read_bytes()).hexdigest()}
data=(json.dumps(report,indent=2)+'\n').encode()
out=HERE/'receipt.json'
if out.exists():assert out.read_bytes()==data
else:
    with out.open('xb')as f:f.write(data)
print(len(checks),sha256(data).hexdigest())
