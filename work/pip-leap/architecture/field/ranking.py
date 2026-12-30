"""Recalculate the delayed rankings from the public study's saved summary."""
from statistics import mean
from fractions import Fraction as F
from collections import Counter
from prices import at,ok

BASKETS={'majors':set('BNB BTC ETH SOL XRP'.split()),'related':set('JUP ORCA PYTH RAY RENDER'.split())}
COSTS=(20,0,50)

def stats(rows,cost=20):
    def avg(data):
        return str(mean(map(F,data))) if rows else None
    l=[r['cases'][str(cost)]for r in rows]
    return dict(n=len(l),wins=sum(F(v['leader'])>0 for v in l),ahead=sum(F(v['gap'])>0 for v in l),
        **{k:avg(z[k]for z in l) for k in ['leader','equal','gap']},
        **{k:avg(z[k]for z in rows) for k in ['mid','signal','delayed']})

def validate(r,i,tag):
    ok(r['sequence']==i and r['block']==i//2 and r['group']==tag and r['first']==at(i),'sequence')
    ok(r['state']in {'paired','missing','single','empty'} and r['supported']is (r['state']=='paired'))
    remainder=r['eligible']
    if remainder is None:
        ok(r['state']=='missing'and r['chosen']is None)
        return
    scores={k:F(v)for k,v in r['scores'].items()}
    ok(set(scores)<=BASKETS[tag] and sorted(scores,key=lambda k:(-scores[k],k+'USDT'))==remainder,'ranking')
    if not remainder:
        ok(r['state']in ('missing','empty') and r['chosen']is None)
        return
    choice=r['chosen']
    ok(remainder[0]==choice and F(r['signal'])==scores[choice])
    if r['state']=='missing':
        ok(len(r['errors'])>0)
        return
    ok(r['supported']==(len(remainder)>=2) and not r['errors'])
    ok(r['durable']is (r['decision_pass']and r['entry_pass']))
    ok(type(r['decision_yes'])is int and 2<=r['decision_yes']<=12 and r['decision_pass']==(r['decision_yes']>=10))
    ok(type(r['entry_yes'])is int and 0<=r['entry_yes']<=12)
    if r['entry_pass']:ok(r['entry_yes']>=10)
    gates=r['gates']
    ok(set(gates)==set('entry_min sale_min decision_flag entry_flag ask_quantity bid_quantity'.split()))
    ok(gates['entry_flag']==r['entry_pass'] and gates['decision_flag']==r['decision_pass'])
    ok(all(type(v)is bool or v is None for v in gates.values()))
    ok(r['necessary']is all(t is True for t in gates.values()))
    ratio=F(r['sale'])/F(r['entry'])
    ok(ratio>0)
    for k,total in [('entry_min',F('.82')),('sale_min',F('.82')*ratio)]:
        ok(gates[k]is (None if r[k]is None else total>=F(str(r[k]))))
    before={k:F(v)+1 for k,v in r['cases']['0']['returns'].items()}
    ok(set(before)==set(remainder) and before[choice]==ratio and all(v>0 for v in before.values()))
    for cost in COSTS:
        expected={k:(10000-cost)*v/10000-1 for k,v in before.items()}
        case=r['cases'][str(cost)]
        ok({k:F(v)for k,v in case['returns'].items()}==expected,'cost')
        leader=expected[choice];mix=mean(expected.values())
        ok(F(case['leader'])==leader and F(case['equal'])==mix and F(case['gap'])==leader-mix,'peer')

def audit(doc):
    trial=doc['study']
    n=trial['through']
    ok(n==doc['through'] and 1<=n<=12 and len(doc['readings'])==4*n and len(doc['files'])==4*n)
    ok(set(trial['rows'])==set(BASKETS)==set(trial['summary']))
    for i,p in enumerate(doc['readings']):
        ok(p['scheduled']==at(i//4)+1200*(i%4) and i==p['index'])
        if p['state']=='ready':
            ok(p['scheduled']<=p['received']<p['scheduled']+90 and 0<=p['received']-p['as_of']<=120)
        else:ok(p['state']=='missing')
    common=set(range(n))
    for key,rows in trial['rows'].items():
        ok(len(rows)==n)
        for i,x in enumerate(rows):
            validate(x,i,key)
            if not x['supported']:common.discard(i)
    ok(trial['joint']==sorted(common))
    for key,rows in trial['rows'].items():
        d=trial['summary'][key]
        supported=[x for x in rows if x['supported']]
        ok(d['counts']==dict(Counter(x['state']for x in rows)))
        ok(stats(supported)==d['primary'] and d['sensitivity']=={str(c):stats(supported,c)for c in COSTS})
        ok(d['flagged']==stats([x for x in supported if x['durable']]))
        ok(d['clearing']==[x['sequence']for x in supported if x['necessary']])
        for label,criterion in [('gate_fails',False),('gate_unknown',None)]:
            for k,v in d[label].items():ok(v==sum(x['gates'][k]is criterion for x in supported))
        ok(stats([x for x in supported if x['sequence']in common])==d['joint'])
        buckets=[stats([x for x in supported if x['block']==b])for b in range(6)]
        full=[i for i,b in enumerate(buckets)if b['n']==2]
        bad=[i for i in full if F(buckets[i]['leader'])<=0 or F(buckets[i]['gap'])<=0]
        ok(d['byblock']==buckets and d['complete_blocks']==full and d['nonpositive']==bad)
        ok(d['criteria']==('failed'if bad else 'met' if len(full)==6 else 'incomplete'))
        ok(d['exclude_block']=={str(k):stats([x for x in supported if x['block']!=k])for k in full})
        ok(d['exclude_coin']=={t:stats([x for x in supported if x['chosen']!=t])for t in set(x['chosen']for x in supported)})
    return n
