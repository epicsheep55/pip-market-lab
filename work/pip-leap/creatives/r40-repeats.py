"""Offline counterexamples. No input files, requests, time sources or live actions.
Schedule split follows Repeats.md, SHA256 8f90a1e70fda5fbfffa0de7a9123f3e62ea40ea1a08fd6bc30774c209f88b185.
All synthetic gross observations below are integer basis points.
"""
from collections import Counter
from fractions import Fraction
from itertools import combinations
from math import comb
from random import Random
from statistics import mean
import json

TEAMS = ('majors','networks','scaling','ai','defi','gaming','infrastructure','memes','payments')
KGRID = 2520
SCALE = 100000 * KGRID
SEED, DRAWS = 17281, 10000
T, C = 'USDT', 'USDC'

def lead(base,bps,quote=T,sale=None):
    return base,bps,quote,(quote if sale is None else sale)

def packet(*seats):
    assert len(seats)<=9
    return tuple(seats)+(None,)*(9-len(seats))

def valid(p):
    if not isinstance(p,tuple) or len(p)!=9:
        return False
    ids=set()
    for row in p:
        if row is None:
            continue
        if not isinstance(row,tuple) or len(row)!=4:
            return False
        base,g,q,b=row
        if not isinstance(base,str) or not base or q not in (T,C) or base in ids:
            return False
        ids.add(base)
    return True

def row_ledger(schedule,stop):
    result=[]
    for t in range(9,stop+1):
        packets=[schedule.get(i) for i in (t-2,t-1,t)]
        if not all(map(valid,packets)):
            result.append(dict(t=t,status='invalid_window'))
            continue
        now=packets[-1]
        ids,returns,skips,any_switch,latest_switch=[],[],[],[],[]
        for team,item in enumerate(now):
            if not item:
                continue
            base,g,quote,exit_quote=item
            matches=[p[team] for p in packets[:2] if p[team] and p[team][0]==base]
            if matches:
                skips.append(len(ids))
                if any(m[2]!=quote for m in matches):
                    any_switch.append(base)
                if matches[-1][2]!=quote:
                    latest_switch.append(base)
            ids.append(base)
            returns.append(g if exit_quote==quote and type(g) is int else None)
        status='empty' if not ids else 'bid_missing' if None in returns else 'complete'
        record=dict(t=t,status=status,bases=ids,returns_bp=returns,repeat_indices=skips,
                    prior_two_quote_switch=any_switch,latest_quote_switch=latest_switch)
        if status=='complete':
            # Score is the contribution to this start. Never reweight retained leaders.
            unit=KGRID//len(ids)
            record['scores']=[(998*g-20000)*unit for g in returns]
            record['gross']=[1000*g*unit for g in returns]
        result.append(record)
    return result

def howmany(d):
    return len(d['scores']),len(d['repeat_indices'])

def delta(d,field='scores'):
    return -sum(d[field][i] for i in d['repeat_indices'])

def null_mean(d):
    k,r=howmany(d)
    return Fraction(-r*sum(d['scores']),k)

def pp(x):
    return round(float(x)/SCALE,12)

def avg(xs):
    return pp(Fraction(sum(xs),len(xs))) if xs else None

def concise(ds):
    n=len(ds)
    if not n:
        return dict(n=0,all_pp=None,skip_pp=None,effect_pp=None)
    all_y=[sum(d['scores']) for d in ds]
    skip_y=[sum(d['scores'])+delta(d) for d in ds]
    gross_y=[delta(d,'gross') for d in ds]
    diffs=[delta(d) for d in ds]
    nulls=[null_mean(d) for d in ds]
    return dict(n=n,all_pp=avg(all_y),skip_pp=avg(skip_y),effect_pp=avg(diffs),
                gross_effect_pp=avg(gross_y),avoided_haircut_pp=avg([a-b for a,b in zip(diffs,gross_y)]),
                expected_equal_count_pp=avg(nulls),excess_pp=avg([a-b for a,b in zip(diffs,nulls)]),
                better=sum(x>0 for x in diffs),tied=sum(x==0 for x in diffs),worse=sum(x<0 for x in diffs),
                all_positive=sum(x>0 for x in all_y),skip_positive=sum(x>0 for x in skip_y))

def report(ledger):
    complete=[d for d in ledger if d['status']=='complete']
    summary=concise(complete)
    summary['status']=dict(Counter(d['status'] for d in ledger))
    summary['first_26']=concise([d for d in complete if d['t']<=34])
    summary['second_26']=concise([d for d in complete if d['t']>=35])
    if not complete:
        return summary
    removed=Counter()
    all_bases=set()
    repeats=[]
    mixed=[]
    pooled_gross=Counter()
    fresh_count=0
    for d in complete:
        K,R=howmany(d)
        all_bases.update(d['bases'])
        pooled_gross.update(d['returns_bp'])
        idx=d['repeat_indices']
        fresh_count+=K-R
        for i in idx:
            x=d['scores'][i]
            repeats.append(x)
            removed[d['bases'][i]]-=x
        if 0<R<K:
            fresh=sum(x for i,x in enumerate(d['scores']) if i not in idx)
            repeated=sum(d['scores'])-fresh
            difference=Fraction(fresh*K,K-R)-Fraction(repeated*K,R)
            mixed.append(difference)
            assert Fraction(delta(d))-null_mean(d)==difference*Fraction(R*(K-R),K*K)
        else:
            assert delta(d)==null_mean(d)
    n=len(complete)
    changes=[delta(d) for d in complete]
    total=sum(changes)
    except_best=Fraction(total-max(changes),n-1) if n>1 else None
    summary.update(
        repeated=len(repeats),fresh=fresh_count,distinct=len(all_bases),
        repeat_bases=len(removed),mixed_starts=len(mixed),
        fresh_minus_repeat_pp=avg(mixed),
        missed_gains=sum(x>0 for x in repeats),avoided_losses=sum(x<0 for x in repeats),
        zero_repeats=sum(x==0 for x in repeats),gross_bp_counts=dict(sorted(pooled_gross.items())),
        prior_two_quote_changes=sum(len(d['prior_two_quote_switch']) for d in complete),
        latest_quote_changes=sum(len(d['latest_quote_switch']) for d in complete),
        omit_best_start_pp=None if except_best is None else pp(except_best),
        zero_one_base_pp={base:pp(Fraction(total-x,n)) for base,x in sorted(removed.items())},
        pooled_effect_pp=pp(Fraction(sum(delta(d)*howmany(d)[0] for d in complete),len(repeats)+fresh_count)))
    return summary

def controls(ledgers):
    # Synthetic twins share counts, so reuse the same seeded masks on both worlds.
    sets=[[d for d in ledger if d['status']=='complete'] for ledger in ledgers]
    layout=list(map(howmany,sets[0]))
    assert all(list(map(howmany,ds))==layout for ds in sets)
    if not layout:
        return [None]*len(sets)
    exact=[]
    target=[]
    lookups=[]
    for ds in sets:
        target.append(sum(map(delta,ds)))
        support=Counter({0:1})
        tables=[]
        for d in ds:
            k,r=howmany(d)
            masks={idx:-sum(d['scores'][i] for i in idx) for idx in combinations(range(k),r)}
            assert len(masks)==comb(k,r)
            tables.append(masks)
            add=Counter(masks.values())
            new=Counter()
            for x,count in support.items():
                for y,num in add.items():
                    new[x+y]+=count*num
            support=new
        denom=sum(support.values())
        assert Fraction(sum(x*c for x,c in support.items()),denom)==sum(map(null_mean,ds))
        ties=support[target[-1]]
        inclusive=sum(c for x,c in support.items() if x>=target[-1])
        exact.append(dict(total_masks=denom,at_least_count=inclusive,
                          equal_count=ties,at_least_fraction=round(inclusive/denom,12)))
        lookups.append(tables)
    # Scores are integral. For at most 52 starts one score unit exceeds 1e-12 pp.
    assert 1/(len(layout)*SCALE)>1e-12
    rng=Random(SEED)
    sample=rng.sample
    args=[(range(k),r) for k,r in layout]
    hit=[0]*len(sets)
    same=[0]*len(sets)
    for _ in range(DRAWS):
        masks=[tuple(sorted(sample(pool,r))) for pool,r in args]
        for i,tables in enumerate(lookups):
            value=sum(table[mask] for table,mask in zip(tables,masks))
            hit[i]+=value>=target[i]
            same[i]+=value==target[i]
    return [dict(exact=e,draws=DRAWS,seed=SEED,at_least_count=h,ties=s,at_least_fraction=h/DRAWS)
            for e,h,s in zip(exact,hit,same)]

def blind():
    L=lead
    return {7:packet(L('A',0,C),L('B',0)),8:packet(L('A',0),L('B',0)),
        9:packet(L('A',-100),L('B',0),L('C',100)),
        10:packet(L('A',None),L('B',100)),11:packet(L('A',0)),12:packet(),
        13:packet(L('B',0),L('C',0)),14:packet(L('C',0),L('B',0)),15:None,
        16:packet(L('A',0),L('B',0)),17:packet(L('A',0),L('B',0)),
        18:packet(L('A',100),L('D',-200),L('E',50))}

def world(kind,twin):
    out={}
    direction=1 if not twin else -1
    L=lead
    for t in range(7,61):
        suffix=str(t)
        if kind=='persistence':
            # A new winner returns once in its own team on the next start.
            fresh=L('X'+suffix,100)
            old=L('X'+str(t-1),100*direction)
            first=[fresh,old] if t%2 else [old,fresh]
            p=packet(*first,L('Y'+suffix,-100*direction))
        elif kind=='rally':
            pair=[-100,-100]
            if t==34:
                pair[int(not twin)]=10000
            p=packet(L('A',pair[0]),L('B'+suffix,pair[1]))
        elif kind=='unequal_K':
            if t%2:
                p=packet(L('A',100*direction))
            else:
                names=[L('seat'+str(i)+'t'+suffix,0) for i in range(9)]
                names[1]=L('B',-100*direction)
                p=packet(*names)
        elif kind=='small_positive':
            g=[15,19,0,10] if not twin else [0,10,15,19]
            p=packet(L('A',g[0]),L('B',g[1]),L('C'+suffix,g[2]),L('D'+suffix,g[3]))
        elif kind=='mixed_weights':
            if t%2:
                p=packet(L('A',-300*direction),L('B'+suffix,0),L('C'+suffix,0),L('D'+suffix,300*direction))
            else:
                p=packet(L('A'+suffix,-175*direction),L('B',175*direction),L('C',175*direction),L('D'+suffix,-175*direction))
        elif kind=='fees_only':
            p=packet(L('A',0),L('B'+suffix,0),L('C'+suffix,0))
        else:
            raise ValueError(kind)
        out[t]=p
    return out

def score_together(schedules,stop):
    ledgers=[row_ledger(s,stop) for s in schedules]
    if len(ledgers)>1:
        one,two=ledgers
        assert [(d['bases'],d['repeat_indices']) for d in one]==[(d['bases'],d['repeat_indices']) for d in two]
        assert Counter(g for d in one for g in d['returns_bp'])==Counter(g for d in two for g in d['returns_bp'])
    result=[report(x) for x in ledgers]
    for item,table in zip(result,controls(ledgers)):
        item['control']=table
    return result

def tests():
    assert not valid(packet(lead('A',0),lead('A',100,C)))
    assert not valid(packet()[:8])
    assert valid(packet())
    assert not valid(None)
    assert score_together([{7:packet(),8:packet(),9:packet()}],9)[0]['effect_pp'] is None
    q={7:packet(lead('A',0,C)),8:packet(lead('A',0)),9:packet(lead('A',100,T,C)),10:packet(lead('A',0))}
    led=row_ledger(q,10)
    assert led[0]['status']=='bid_missing' and led[1]['repeat_indices']==[0]
    other={t:packet(lead(str(t),0)) for t in range(7,61)}
    other[34]=packet(lead('Carry',0))
    other[36]=packet(lead('Carry',100))
    other[13]=packet(lead('Missing',None))
    other[20]=None
    other[21]=packet(lead('Q',100))
    other[22]=packet(lead('Q',100))
    rows=row_ledger(other,60)
    assert [d['t'] for d in rows if d['status']!='complete']==[13,20,21,22]
    assert next(d for d in rows if d['t']==36)['repeat_indices']==[0]
    assert report(rows)['first_26']['n']==22 and report(rows)['second_26']['n']==26

def run():
    tests()
    case=blind()
    blindrows=row_ledger(case,18)
    first=score_together([case],18)[0]
    assert first['n']==5 and first['effect_pp']==.08 and first['gross_effect_pp']==0
    assert first['omit_best_start_pp']==-.0165 and first['control']['exact']['at_least_count']==5
    assert first['prior_two_quote_changes']==1 and first['latest_quote_changes']==0
    assert first['repeated']==4 and first['fresh']==7 and first['repeat_bases']==2
    result={'blind':first,'blind_rows':blindrows}
    names=['persistence','rally','unequal_K','small_positive','mixed_weights','fees_only']
    for k in names:
        schedules=[world(k,False)]
        if k!='fees_only':
            schedules.append(world(k,True))
        values=score_together(schedules,60)
        if k!='unequal_K':
            for t in range(9,61):
                assert len({tuple(sorted(x[1] for x in s[t] if x)) for s in schedules})==1
        if len(values)==2:
            field='effect_pp' if k in names[:3] else 'excess_pp'
            assert values[0][field]*values[1][field]<0
        result[k]=values
    assert result['fees_only'][0]['excess_pp']==0
    return result

if __name__=='__main__':
    print(json.dumps(run(),separators=(',',':')))

