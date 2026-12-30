"""Exhaustive synthetic sweep. Imports offline calculation code only."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
SOURCE=LAB/'first_cost'
sys.path[:0]=[str(HERE),str(SOURCE)]
import replica as r
import bound


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def keep(name,result):
    path=HERE/name
    payload=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as file:
            file.write(payload)
    r.need(path.read_bytes()==payload,'immutable '+name)
    return sha(path)


def audit(case):
    margin=r.bounds(case)
    entry,fee,hi=bound.limit(case)
    r.need((entry,fee,hi)==(margin['entry_nano'],margin['exit_nano'],margin['maximum']),'charges')
    r.need(r.key(case)==bound.name(case),'scenario label')
    lo=margin['minimum']
    first=last=None
    no=room=cut=0
    score=bound.test
    # No upper-envelope assumption here. Accumulate every passing exact principal.
    for principal in range(420000,820001):
        amount=principal*1000
        admissible=(amount+entry<=820000000 and
                    amount*97-fee*100>(amount+entry)*85 and
                    (amount-2*fee)*20>=amount*19)
        if admissible:
            if first is None:
                first=principal
            last=principal
            room+=1
            expected='room'
        elif first is None:
            no+=1
            expected='impossible'
        else:
            cut+=1
            expected='smaller'
        if admissible!=(lo<=principal<=hi) or score(principal,case)!=expected:
            raise ValueError(f'boundary {case} {principal}')
    r.need((first,last)==((lo,hi) if lo<=hi else (None,None)),'admissible interval')
    for p in (None,True,False,420000.0,'420000',0,419999,820001):
        r.need(score(p,case)==r.classify(p,margin)=='unknown','unknown plan')
    witnesses={str(p):r.classify(p,margin) for p in (420000,620000,700000,820000,lo-1,lo,hi,hi+1)}
    return dict(**margin,first_feasible=first,last_feasible=last,
                offers=dict(impossible=no,room=room,smaller=cut),witnesses=witnesses)


def run():
    r.need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode
           and sys.flags.no_site,'Python 3.12 -I -B -S')
    sources={k:sha(HERE/k) for k in ('replica.py','thresholds.py')}
    operator=sha(SOURCE/'bound.py')
    r.need(set(bound.CASES)==set(r.CASES) and len(bound.CASES)==len(r.CASES)==54,'case matrix')
    # Exact equality in the strict mark test would be unsafe. These charges put it at 637,500.
    equality=r.limits(90_000_000,0)
    r.need(equality['minimum']==637501 and r.classify(637500,equality)=='impossible'
           and r.classify(637501,equality)=='room','strict equality')
    # Equality on the reverse test is permitted in this artificial comparison.
    reverse=r.limits(0,15_000_000)
    r.need(reverse['minimum']==600000 and r.classify(599999,reverse)=='impossible'
           and r.classify(600000,reverse)=='room','inclusive reverse')
    result={r.key(c):audit(c) for c in r.CASES}
    costs={(x['entry_nano'],x['exit_nano']) for x in result.values()}
    full=sum(x['feasible'] for x in result.values())
    totals=Counter()
    for x in result.values():
        totals.update(x['offers'])
    r.need(sum(totals.values())==54*400001 and operator==sha(SOURCE/'bound.py'),'sweep')
    summary=dict(conditions=len(result),unique_cost_pairs=len(costs),nonempty_intervals=full,
                 tests=sum(totals.values()),invalid_tests=8*54,
                 nonbinding_reverse=all(x['reverse_minimum']<420000 for x in result.values()),
                 exact_mark_excluded=True,exact_reverse_included=True)
    print(keep('thresholds.json',dict(sources=sources,calculation=operator,summary=summary,grid=result)))
    print(summary)


if __name__=='__main__':
    run()
