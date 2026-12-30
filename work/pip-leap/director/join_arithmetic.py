"""Independent arithmetic on two anonymized summaries, period B only.

No reading outside the caller's supplied bytes. No opening or sale is
reconstructed from discarded event-level information. Printed decimal
means are used only to bound or uniquely certify integer aggregate sums.
"""
from math import floor,ceil
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json

SUPPORT="66852f8e4fe7d17ceab4bde01f00fdffd13837818133b51dbd5499a5f60ae989"
JOIN="4c7193dc5f5e01bb3d6dac3bf2f9f37ad5b97775af81772e20e12ddf2d03620d"
P=723662
FEE=6129
R=F(6129,100000)
C=F("0.9680325452380952")
EPS=F(1,2*10**10)
CHARGES=(0,1521825)
INDICES=set(product(CHARGES,(0,1)))
COMPLETE={'full_impact','cost'}
PLAN='b3e8cceecceca39abff309d963d7993989140115315cbb22a2541b5b8e8b165c'

def same(a,b):
    if a!=b or ((type(a)is bool or type(b)is bool)and a is not b):
        raise ValueError(('mismatch',str(a)[:150],str(b)[:150]))

def bounded(x,error=EPS):
    if abs(x)>error:
        raise ValueError(('outside display rounding',float(x),float(error)))

def verified(blob,digest):
    same(sha256(blob).hexdigest(),digest)
    return json.loads(blob)

def clause_cost(held):
    return P+FEE+R*held

def unrounded(stress):
    return P*C*F(100-stress,100)

def floor_range(estimate,error,k,total):
    """The sum of k nonnegative separately floored quantities."""
    if total>floor(estimate+error)or total<floor(estimate-error)-k+1:
        raise ValueError(('integer aggregate bound',k,total,float(estimate),float(error)))

def unique_integer(value,epsilon):
    a=ceil(value-epsilon)
    b=floor(value+epsilon)
    same(a,b)
    return a

def columns(rows):
    return {(v['held'],v['stress']):v for v in rows['cases']}

def totals(row):
    """Reconcile reported pre-cost means and profits in cents.
    A median of two amounts uses denominator two. It is not a sum
    across the entire subgroup. Omissions are always within the group.
    """
    n=row['eligible']
    k=row['known']
    missing=row['unseen']
    same(n,k+missing)
    same(row['status'].get('seen',0),k)
    same(row['status'].get('absent',0),missing)
    same(0<=row['over175']<=row['over4']<=row['positive']<=k,True)
    bounded(F(row['lower'])-F(row['positive']*100,n))
    bounded(F(row['upper'])-F((row['positive']+missing)*100,n))
    same(sum(row['priced_reference'].values())<=k,True)
    for c,value in row['priced_reference'].items():
        same(0<=value<=row['reference'][c],True)
    c=columns(row)
    same(len(row['cases']),4)
    same(set(c),INDICES)
    exact={}
    weights={'mean':k,'omit1':max(0,k-1),'omit2':max(0,k-2),'median':0 if not k else 2 if k%2==0 else 1}
    for ix,r in c.items():
        D,stress=ix
        same(0<=r['positive']<=row['positive'],True)
        same(r['positive']<=c[0,stress]['positive'] and r['positive']<=c[D,0]['positive'],True)
        same(set(r['cents']),set(weights))
        sums={}
        for label,n0 in weights.items():
            if n0==0:
                same((row['pct'][label],r['cents'][label]),(None,None))
                sums[label]=0
                continue
            net=F(r['cents'][label])*10000
            received=unique_integer((clause_cost(D)+net)*n0,EPS*10000*n0)
            expected=n0*unrounded(stress)*(1+F(row['pct'][label])/100)
            floor_range(expected,n0*unrounded(stress)*EPS/100,n0,received)
            sums[label]=received
        for j,old,new in [(1,'mean','omit1'),(2,'omit1','omit2')]:
            if k<j:continue
            a,b=weights[old],weights[new]
            point=a*F(row['pct'][old])-b*F(row['pct'][new] or '0')
            expected=(1+point/100)*unrounded(stress)
            floor_range(expected,(a+b)*unrounded(stress)*EPS/100,1,sums[old]-sums[new])
        exact[ix]=sums
    for i in (0,1):
        same(exact[0,i],exact[1521825,i])
        for field in weights:
            same(exact[0,i][field]<=exact[0,0][field],True)
    return exact

def validate_partition(parent,children,store):
    items=list(children)
    for key in ('eligible','positive','known','unseen','over4','over175'):
        same(parent[key],sum(row[key] for row in items))
    for label in ('reference','priced_reference'):
        for key,value in parent[label].items():
            same(value,sum(row[label][key]for row in items))
    n=parent['known']
    if n:
        weighted=sum(F(g['pct']['mean']or '0')*g['known']for g in items)
        bounded(F(parent['pct']['mean'])*n-weighted,2*n*EPS)
    top=store[id(parent)]
    for ix in INDICES:
        same(columns(parent)[ix]['positive'],sum(columns(g)[ix]['positive'] for g in items))
        same(top[ix]['mean'],sum(store[id(g)][ix]['mean']for g in items))
        # Check decomposition of the two largest amounts using the two
        # highest amounts in each partition. No individual timestamps needed.
        values=[]
        for g in items:
            z=store[id(g)][ix]
            if g['known']:values.append(z['mean']-z['omit1'])
            if g['known']>=2:values.append(z['omit1']-z['omit2'])
        values.sort(reverse=True)
        if n:same(top[ix]['mean']-top[ix]['omit1'],values[0])
        if n>=2:same(top[ix]['omit1']-top[ix]['omit2'],values[1])

def validate_cohort(cohort,source):
    origin=source['route']['all']
    same(cohort['sources'],{tag:r['checks']for tag,r in origin.items()})
    same(cohort['reviews'],source['reviews'])
    same(cohort['mints'],source['mints'])
    same(cohort['complete'],sum(origin[c]['checks']for c in COMPLETE))
    same(set(cohort['by_reason'])<=set(origin),True)
    # Dispositions with no later-eligible entries need not be represented
    # in by_reason. A missing eligible cell fails the partition checks below.
    same(sum(cohort['sources'].values()),cohort['reviews'])
    for event,g in cohort['by_reason'].items():
        same(g['eligible']<=origin[event]['checks'],True)
    groups=cohort['groups']
    source_price=source['episodes']['price']
    allrows=groups['all']
    same(cohort['kept'],source['episodes']['kept'])
    same(cohort['time']+allrows['eligible'],cohort['kept'])
    same((allrows['eligible'],allrows['known'],allrows['unseen'],allrows['positive'],allrows['over4'],allrows['over175']),
         tuple(source_price[k]for k in ['eligible','seen','missing','positive','four','seventeen_half']))
    for i,j in [('mean','mean'),('median','median'),('omit1','omit_best')]:
        bounded(F(allrows['pct'][i])-F(source_price[j]))
    cells=[*groups.values(),*cohort['by_reason'].values()]
    store={id(row):totals(row)for row in cells}
    validate_partition(groups['all'],[groups['complete'],groups['incomplete']],store)
    for flag,label in [(True,'complete'),(False,'incomplete')]:
        children=[entry for key,entry in cohort['by_reason'].items()if (key in COMPLETE)==flag]
        validate_partition(groups[label],children,store)
    return store

def crossing(k,m,total,D,stress,mode='positive'):
    """Threshold for m missing gross returns applied to the same m stakes.
    The observed k are fixed. No claim about actual missing outcomes.
    """
    same(m>=1 and k>=0,True)
    residual=(k+m)*clause_cost(D)-total
    target=floor(residual)+1 if mode=='positive' else ceil(residual)
    same(target>0,True)
    equal=m*ceil(F(target,m))
    sure=target+m-1
    rate=lambda a:100*(F(a,m)/unrounded(stress)-1)
    # Sharpness fixtures. Values are positive realistic sale receipt sizes.
    common=target//m
    exact=[common]*(m-1)+[target-common*(m-1)]
    same(sum(map(floor,exact)),target)
    if m>=2:
        # At the same unrounded sum, one distribution clears the prescribed
        # integer threshold and the other misses it by exactly one micro.
        one_less=exact.copy()
        one_less[-1]-=1
        ell=[F(v)+F(2*m-1,2*m) for v in one_less]
        ok=[F(v)for v in exact]
        ok[-1]+=F(2*m-3,2)
        same(sum(ell),sum(ok))
        same(sum(ell),sure-F(1,2))
        same(sum(map(floor,ell)),target-1)
        same(sum(map(floor,ok))>=target,True)
    return dict(target=target,equal_target=equal,sure_target=sure,necessary_mean_pp=rate(target),
        identical_mean_pp=rate(equal),sufficient_mean_pp=rate(sure))

def stress_summary(row,amounts):
    n,k,m=row['eligible'],row['known'],row['unseen']
    out=[]
    for ix in sorted(INDICES):
        D,h=ix
        H=clause_cost(D)
        u=unrounded(h)
        paid=amounts[ix]['mean']
        reduced=amounts[ix]['omit1']
        restricted=floor(u*F(47,40))
        biggest=paid-reduced
        needs=floor(k*H-reduced)+1
        out.append(dict(held=D,stress=h,priced=k,missing=m,known_nominal_micro=paid,
            known_net_micro=paid-k*H,known_best_net_micro=biggest-H,
            known_without_best_net_micro=reduced-(k-1)*H,
            replace_best_with_17_5_ceiling_micro=reduced+min(restricted,biggest)-k*H,
            known_best_threshold_pp=100*(needs/u-1),
            flat_or_better=crossing(k,m,paid,D,h,'flat'),
            positive=crossing(k,m,paid,D,h),
            omit_observed_best_positive=crossing(k-1,m,reduced,D,h)))
    return out


def limited(cohort,store,key):
    """Sensitivity to the existing 17.5% bin, not a new acceptance test."""
    row=cohort['groups'][key]
    n,k,m=row['eligible'],row['known'],row['unseen']
    chosen=[v for tag,v in cohort['by_reason'].items() if key=='all'or tag in COMPLETE]
    high=[v for v in chosen if v['over175']]
    same(all(x['over175']==1 for x in high),True)
    same(len(high),row['over175'])
    out=[]
    for ix in sorted(INDICES):
        D,h=ix
        H=clause_cost(D)
        u=unrounded(h)
        vals=store[id(row)][ix]
        total=vals['mean']
        largest=total-vals['omit1']
        high_credits=[store[id(v)][ix]['mean']-store[id(v)][ix]['omit1']for v in high]
        cap=floor(u*F(47,40))
        same(min(high_credits)>=cap,True)
        penalty=sum(high_credits)-len(high_credits)*cap
        known=total-k*H-penalty
        best=known+m*(cap-H)
        robust=best-(cap-H)
        # Uncapped missing amounts. Removing any one of the n credits must
        # leave more than (n-1) times the stake, allowance and deposit debit.
        need=floor((n-1)*H-total)+1
        min_sum_observed=need+largest
        min_other=need
        min_sum_hidden=ceil(F(m*need,m-1))
        a=max(min_sum_observed,min_sum_hidden)
        y,r=divmod(a,m)
        minimal=[y+int(j<r)for j in range(m)]
        same(sum(minimal),a)
        same(total+a-max([largest,*minimal])>(n-1)*H,True)
        prior=a-1
        same(prior<min_sum_observed or prior-ceil(F(prior,m))<min_other,True)
        uniform=ceil(F(a,m))
        # A large unbalanced future observation can make the overall sum
        # look good while still failing a deletion. No inferred future value.
        out.append(dict(held=D,stress=h,cap_pp='17.5',resale_at_cap_micro=cap,
           count_above_cap=len(high),reduction_micro=penalty,known_capped_net_micro=known,
           all_missing_at_cap_upper_micro=best,upper_after_one_top_deletion_micro=robust,
           uncapped_delete_one=dict(needed_missing_sum_if_known_best_removed=min_sum_observed,
               needed_missing_sum_excluding_largest_missing=min_other,
               least_feasible_missing_sum=a,
               identical_credit_to_survive=uniform,identical_gross_threshold_pp=100*(uniform/u-1))))
    return out

def audit(joint,support):
    doc=verified(joint,JOIN)
    raw=verified(support,SUPPORT)
    same(doc['sample'],raw['label'])
    same(doc['public_reviews'],2730)
    same(doc['sources']['route_review/support-b.json'],SUPPORT)
    same(doc['sources']['joint/Plan.md'],PLAN)
    same(doc['sources']['route_review/detail-b.json'],raw['input'])
    same(set(doc['cohorts']),set(raw['groups']))
    out={}
    groups=0
    for key,cohort in doc['cohorts'].items():
        store=validate_cohort(cohort,raw['groups'][key])
        groups+=len(store)
        cells=cohort['groups']
        links={k:{v:row[v]for v in ('known','unseen')} for k,row in cells.items()}
        out[key]=dict(links=links,from_topics={k:r['over175'] for k,r in cohort['by_reason'].items() if r['over175']},
            thresholds={k:stress_summary(cells[k],store[id(cells[k])])for k in ('all','complete')})
        if key=='aligned':out[key]['capped']={k:limited(cohort,store,k)for k in ('all','complete')}
    return dict(join=JOIN,support=SUPPORT,groups_checked=groups,scenarios_checked=4*groups,examples=out,
                scope='A consistency audit of released period B marginals, categories, and joined arithmetic. No raw review keys or hidden returns were observed.')
