"""Independent validation of price subsets and the integer cash bounds. Offline."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction as F
from decimal import Decimal as D,localcontext
from math import floor
import json
HERE=Path(__file__).resolve().parent
PIN='4c7193dc5f5e01bb3d6dac3bf2f9f37ad5b97775af81772e20e12ddf2d03620d'
KEYS=('eligible','known','positive','unseen','over4','over175')
def check(ok):
    if not ok:raise ValueError('aggregate evidence failed')
def readfile(p):
    check(p.is_file()and p.resolve()==p and p.stat().st_size<=1000000)
    return p.read_bytes()
def near(x,y):
    return abs(x-y)<=F(1,2*10**10)
def fixed(x):
    with localcontext(prec=80):
        return format(D(x.numerator)/D(x.denominator),'.9f')
def exact_gross(q,m,deposit):
    # The mean is printed to ten fractional digits in cents. This interval
    # contains at most one whole-micro sum of the original resale amounts.
    basis=F(723662)+(100000+deposit)*F('0.06129')
    scaled=(F(m)*10000+basis)*q
    width=F(q,2000000)
    result=round(scaled)
    check(2*width<1 and scaled-width<=result<=scaled+width)
    return basis,result
def hurdle(records,case):
    n=records['eligible'];q=records['known'];m=records['unseen']
    check(n==q+m and q>0 and m>0)
    basis,gross=exact_gross(q,case['cents']['mean'],case['held'])
    target=floor(n*basis)+1-gross
    check(target>0 and gross+target>n*basis>=gross+target-1)
    each=723662*F('0.9680325452380952')*F(100-case['stress'],100)
    low=100*(F(target,m)/each-1)
    high=100*(F(target+m-1,m)/each-1)
    # Sum of floors is bounded above by floor of the sum and below by
    # floor of the sum minus (m-1). Both bounds apply to nonnegative values.
    check(floor(each*m*(1+low/100))==target)
    check(floor(each*m*(1+high/100))-(m-1)==target)
    best=None;needed=None;limited=None
    if q>1:
        cost,others=exact_gross(q-1,case['cents']['omit1'],case['held'])
        check(cost==basis and others<=gross)
        best=fixed((gross-others-basis)/10000)
        if q*basis>others:
            needed=fixed(100*((floor(q*basis-others)+1)/each-1))
        if gross-others>floor(each*F('1.175')):
            limited=fixed((others+floor(each*F('1.175'))-q*basis)/10000)
    return dict(deposit=case['held'],worse=case['stress'],known_gross=gross,additional=target,
        low_pct=fixed(low),high_pct=fixed(high),best_cents=best,required_best_pct=needed,capped_total_cents=limited)
def recombine(whole,subs):
    for k in KEYS:check(sum(x[k]for x in subs)==whole[k])
    check(whole['unseen']+whole['known']==whole['eligible'])
    check(whole['known']>=whole['positive']>=whole['over4']>=whole['over175']>=0)
    for k in ('reference','priced_reference'):
        for s in ('fixed','unknown','aligned'):check(sum(x[k][s]for x in subs)==whole[k][s])
    for k,case in enumerate(whole['cases']):
        total=0
        for x in subs:
            p=x['cases'][k]
            check((case['held'],case['stress'])==(p['held'],p['stress']))
            if x['known']:
                _,t=exact_gross(x['known'],p['cents']['mean'],p['held'])
                total+=t
            else:check(p['cents']['mean']is None)
        if whole['known']:check(total==exact_gross(whole['known'],case['cents']['mean'],case['held'])[1])
        check(case['positive']==sum(x['cases'][k]['positive']for x in subs))
def prove():
    raw=readfile(HERE/'Join.json')
    check(sha256(raw).hexdigest()==PIN)
    j=json.loads(raw)
    for filename,h in j['code'].items():check(sha256(readfile(HERE/filename)).hexdigest()==h)
    for name,h in j['sources'].items():
        if name.startswith('joint/'):check(sha256(readfile(HERE/Path(name).name)).hexdigest()==h)
    support=HERE/'support-b.json'
    if not support.is_file():support=HERE.parent/'route_review/support-b.json'
    saved=readfile(support)
    check(sha256(saved).hexdigest()==j['sources']['route_review/support-b.json'])
    original=json.loads(saved)['groups']
    check(j['sample']=='b'and j['public_reviews']==2730 and set(j['cohorts'])==set(original)=={'aligned','comparison'})
    out={}
    for name,cohort in j['cohorts'].items():
        old=original[name];ep=old['episodes'];pct=ep['price']
        split=cohort['groups'];reasons=cohort['by_reason']
        base=split['all']
        check(cohort['reviews']==old['reviews']and cohort['mints']==old['mints'])
        check(cohort['kept']==ep['kept']==cohort['time']+base['eligible'])
        check(cohort['sources']=={k:v['checks']for k,v in old['route']['all'].items()})
        check(sum(cohort['sources'][k]for k in ('cost','full_impact'))==cohort['complete'])
        check(all(cohort['sources'][k]>=v['eligible']for k,v in reasons.items()))
        for a,b in zip(KEYS,['eligible','seen','positive','missing','four','seventeen_half']):check(base[a]==pct[b])
        for a,b in [('mean','mean'),('median','median'),('omit1','omit_best')]:
            check(near(F(base['pct'][a]),F(pct[b])))
        check(set(split)=={'all','complete','incomplete'})
        recombine(base,[split['complete'],split['incomplete']])
        for code in ('complete','incomplete'):
            recombine(split[code],[v for k,v in reasons.items()if (k in ('cost','full_impact'))==(code=='complete')])
        block={}
        for key,subset in split.items():
            check([(v['held'],v['stress'])for v in subset['cases']]==[(0,0),(0,1),(1521825,0),(1521825,1)])
            check(subset['reference']['fixed']==0 and subset['reference']['unknown']==0)
            block[key]=[hurdle(subset,z)for z in subset['cases']]
        out[name]=block
    return dict(sample=j['sample'],pin=PIN,groups=j['cohorts'],hurdles=out)
if __name__=='__main__':
    for group,rows in prove()['hurdles'].items():
        for k,bins in rows.items():
            print(group,k,'needed',bins[0]['low_pct'],bins[2]['low_pct'],'top capped total',bins[0]['capped_total_cents'])
