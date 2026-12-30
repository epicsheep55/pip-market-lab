"""Bind the four-study reading to the separate per-event reconstruction."""
from pathlib import Path
from fractions import Fraction
import hashlib
import json
import sys
assert sys.version_info[:2] == (3,12)

HERE=Path(__file__).resolve().parent
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
ref, replay=HERE/'Reference.json',HERE/'critic'/'Expectations-v1.json'
main,critic=[json.loads(f.read_bytes()) for f in (ref,replay)]
cases=main['combinations']
ledger=critic['calendars']
assert len(cases)==48 and set(cases)==set(ledger)
assert all(critic['hashes'][key]==v==digest(HERE.parent/key) for key,v in main['sha256'].items())
stats={}
def check(tag,truth):
    assert truth,(key,tag)
    stats[tag]=stats.get(tag,0)+1
def net(ending):
    return ending-8_000_000 if ending is not None else None
for key,a in cases.items():
    b=ledger[key]
    check('label',a['name']==b['label'])
    for fld in ['strict','scheduled','closed']:
        check(fld,a[fld]==b[fld])
    check('canceled',b['canceled']==int(a['exclusion']=='canceled'))
    check('unknown',b['unpriced']==int(a['exclusion']=='unresolved'))
    check('before_gap',b['prefix_before_gap']==a['before_first_gap'])
    check('reference',a['week']['anchor']==b['reference'])
    check('week_eligible',a['week']['eligible']==b['weekly_comparable'])
    check('memory_eligible',a['memory']['eligible']==b['memory_comparable'])
    check('weekly_groups',a['week']['mixed_groups']==b['weekly_mixed_groups'])
    check('sol',a['standard_sol']==b['standard']['sol'])
    if a['strict']:
        check('standard_original',a['standard_original']==net(b['standard']['original']['ending']))
        check('week_expected',abs(Fraction(a['week']['random_micro'])-Fraction(*b['matched_weekly_closed_only']))<=Fraction(1,2000))
        check('week_won', (Fraction(a['week']['selection_micro'])>0)==
              (a['week']['standard']>Fraction(*b['matched_weekly_closed_only'])))
    if a['memory']['eligible']:
        check('memory_expected',abs(Fraction(a['memory']['random_micro'])-Fraction(*b['memory_expectation']))<=Fraction(1,20000))
        check('memory_choice',a['memory']['choice']==bool(b['memory_mixed_groups']))
        check('memory_won',(Fraction(a['memory']['selection_micro'])>0)==
              (a['memory']['standard']>Fraction(*b['memory_expectation'])))
    h=a['higher_original_funding']
    o=b['higher']['original']
    for label,val in [('status',o['status']),('closed',o['sales']),('prefix_net',o['closed_net']),('net',net(o['ending']))]:
        check('funded_'+label,h[label]==val)
    for rate in ('standard','higher'):
        check('hindsight',a['hindsight'][rate]==b[rate]['upper'])
        for x,y in [('week','week'),('memory','five')]:
            check(x+'_sales',a[x]['retained_closed']==b[rate][y]['sales'])
            check(x+'_net',a[x][rate]==net(b[rate][y]['ending']))
            if rate=='standard' and a[x][rate] is not None:
                check(x+'_less_best',a[x]['without_best']==b[rate][y]['without_best_positive'])
        if a['turnover'] is not None:
            t=a['turnover'][rate]
            v=b['turnover'][rate]
            check('turnover_eligible',t['status']==v['eligibility'])
            check('turnover_net',t['filtered_net']==v['challenge']['net'] and t['baseline_net']==v['base']['net'])
            check('turnover_sales',t['original_closed']==v['base']['n'] and t['filtered_closed']==v['challenge']['n'])
            check('turnover_vetoes',t['vetoes']==v['challenge']['vetoes'])
            check('turnover_sol',t['sol']==v['base']['hold_sol'])
            if a['strict']:
                check('turnover_change',t['change']==v['closed_change'])
                check('turnover_cost',t['saved_charges']==v['closed_saved'])
                check('turnover_price',t['price_change']==v['closed_price_change'])
out=dict(calendars=len(cases),checks=sum(stats.values()),groups=stats,
         sha256={str(f.relative_to(HERE).as_posix()):digest(f) for f in [ref,replay,HERE/'reference.py',Path(__file__).resolve(),HERE/'critic/sweep.py']})
target=HERE/'Match.json'
payload=(json.dumps(out,indent=2,sort_keys=True)+'\n').encode()
if target.exists():
    assert target.read_bytes()==payload
else:
    target.write_bytes(payload)
print('Matched',out['checks'],'groups of fields across',out['calendars'],'calendars.')
