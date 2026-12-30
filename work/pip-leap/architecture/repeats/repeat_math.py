"""Analyze exposure to repeat signals. Pure functions, no data collection."""
from collections import Counter,defaultdict
from fractions import Fraction as Q
from statistics import mean
import random,math
FIRST=9
SEED=17281
COST=Q(998,1000)
def check(b):
    if not b:raise ValueError('Invalid input for repeat study')
def ratio(x):
    check(type(x) in (int,float,str,Q))
    return Q(str(x))
def average(v):
    return float(mean(v)) if v else None
def as_number(x):
    return float(x) if x is not None else None

def tag(history,teams,first=FIRST):
    """History is a list of (one-based start, category -> leader or None). A missing team key means faulty observation."""
    check(len(teams)==len(set(teams))>0 and len(history)>=3 and first>=3)
    prior={};classified=[]
    for j,(n,entries) in enumerate(history):
        check(n==first-2+j and type(n) is int)
        check(set(entries).issubset(teams))
        ids=set()
        for name,le in entries.items():
            if le is None:continue
            check(le['base'] not in ids and le['quote'] in ('USDC','USDT') and le['base'].isalnum())
            check(10<=le['yes']<=12 and type(le['yes'])is int and ratio(le['ask'])>0)
            check(le['later_bid']is None or ratio(le['later_bid'])>0)
            ids.add(le['base'])
        prior[n]=entries
        if n<first:continue
        wrong=[i for i in (n-2,n-1,n) if set(prior[i])!=set(teams)]
        if wrong:
            classified.append(dict(start=n,state='invalid_context',unavailable=wrong,rows=[]));continue
        def prepare(k):
            r=entries[k]
            matches=[n-i for i in (n-1,n-2) if prior[i][k] and prior[i][k]['base']==r['base']]
            swap=any(prior[n-d][k]['quote']!=r['quote'] for d in matches)
            return dict(category=k,repeat=bool(matches),distance=matches,quote_switch=swap,
                        base=r['base'],quote=r['quote'],yes=r['yes'],ask=r['ask'],bid=r['later_bid'])
        rows=[prepare(k) for k in teams if entries[k] is not None]
        label='empty' if not rows else 'unpriced' if any(x['bid'] is None for x in rows)else 'priced'
        classified.append(dict(start=n,state=label,unavailable=[],rows=rows))
    return classified

def returns(x):
    return 100*(COST*ratio(x['bid'])/ratio(x['ask'])-1)

def period(groups):
    kt=[];values=[];sparse=[];fresher=[];effects=defaultdict(list)
    segments=[];observations=Counter()
    for group in groups:
        if group['state']!='priced':continue
        rows=group['rows'];k=len(rows)
        y=[returns(r) for r in rows];skips=[i for i,r in enumerate(rows) if r['repeat']]
        kept=[v for i,v in enumerate(y) if i not in skips]
        away=[y[i] for i in skips]
        base=mean(y);after=sum(kept,Q(0))/k
        effect=after-base;expected=-base*len(skips)/k
        check(effect==-sum(away,Q(0))/k)
        for r,v in zip(rows,y):
            h='repeat' if r['repeat'] else 'fresh'
            observations[h]+=1
            observations[h+('_positive' if v>0 else '_negative' if v<0 else '_zero')]+=1
            if r['repeat']:
                effects[r['base']].append(-v/k)
                if r['quote_switch']:observations['switched']+=1
        pair=mean(kept)-mean(away) if kept and away else None
        if pair is not None:fresher.append(pair)
        kt.append((group['start'],y,skips))
        values.append((base,after,effect,expected))
        segments.append(dict(start=group['start'],weight_denominator=k,skipped=len(away),
                original=float(base),with_cooldown=float(after),change=float(effect),
                uniform=float(expected),fresh_less_repeat=as_number(pair),
                leaders=[dict(r,net=float(v)) for r,v in zip(rows,y)]))
    actual=[v[2]for v in values]
    s=len(values);skip_n=sum(bool(j) for _,_,j in kt)
    best=max(range(s),key=actual.__getitem__,default=None)
    classes=Counter(r['state']for r in groups)
    diff=mean(actual) if actual else None
    tally=dict(starts=len(groups),matched=s,empty=classes['empty'],unpriced=classes['unpriced'],
        invalid=classes['invalid_context'],starts_with_skip=skip_n,
        planned=sum(len(r['rows']) for r in groups),planned_repeat=sum(x['repeat'] for r in groups for x in r['rows']),
        bases=len({r['base'] for g in groups if g['state']=='priced' for r in g['rows']}),
        original=average([v[0] for v in values]),with_cooldown=average([v[1] for v in values]),change=as_number(diff),
        observations=dict(observations),original_positive=sum(v[0]>0 for v in values),
        retained_positive=sum(v[1]>0 for v in values),improved=sum(v>0 for v in actual),ties=actual.count(0),
        expected=average([v[3] for v in values]),
        less_uniform=average([v[2]-v[3] for v in values]),
        within_starts=len(fresher),fresh_less_repeat=average(fresher),
        omit_base={b:dict(uses=len(xs),without=float(diff-sum(xs)/s)) for b,xs in sorted(effects.items())},
        best=kt[best][0] if best is not None else None,
        without_best=average([v for i,v in enumerate(actual)if i!=best]))
    check(s+tally['invalid']+tally['empty']+tally['unpriced']==len(groups))
    return tally,segments,kt

def sample_control(measurements):
    if not measurements:return None
    values=[([float(-v/len(y)) for v in y],len(skips)) for _,y,skips in measurements]
    trials=10000;rng=random.Random(SEED);n=len(values)
    exact=mean(-sum((y[i]for i in skips),Q(0))/len(y) for _,y,skips in measurements)
    results=[];tolerance=1e-12
    for draw in range(trials):
        vals=[]
        for changes,k in values:
            ids=rng.sample(range(len(changes)),k)
            vals.extend(changes[z] for z in ids)
        results.append(math.fsum(vals)/n)
    target=float(exact)
    n_above=sum(x>target+tolerance for x in results)
    n_equal=sum(abs(x-target)<=tolerance for x in results)
    return dict(mean=average(results),seed=SEED,trials=trials,above=n_above,equal=n_equal,at_least=n_above+n_equal)

def evaluate(groups):
    table,start_records,series=period(groups)
    split=[period([x for x in groups if (x['start']-FIRST)//26==j])[0]for j in [0,1]]
    return dict(total=table,halves=split,random=sample_control(series),records=start_records)
