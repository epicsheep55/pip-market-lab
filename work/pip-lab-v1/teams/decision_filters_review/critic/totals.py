"""PIP-188. Distinguish strict cohort, original source cohorts and conditional affordability."""
from pathlib import Path
from fractions import Fraction as F
from statistics import median
import json,sys,hashlib

assert __debug__ and sys.version_info[:2]==(3,12)
here=Path(__file__).resolve().parent
raw=(here/'Expectations-v1.json').read_bytes()
data=json.loads(raw)['calendars']
def exact(x):
    return [x.numerator,x.denominator]
def roll(records,name):
    a=[v['standard'][name] for v in records]
    field='matched_weekly_closed_only' if name=='week' else 'memory_expectation'
    mixed='weekly_mixed_groups' if name=='week' else 'memory_mixed_groups'
    margins=[r['standard'][name]['closed_net']-F(*r[field]) for r in records]
    vs_orig=[r['standard'][name]['closed_net']-r['standard']['original']['closed_net'] for r in records]
    can_choose=[m for m,r in zip(margins,records,strict=True) if r[mixed]]
    funded=[r for r in records if r['higher']['paired_five_valid']]
    assert all(r['higher'][name]['status']=='complete' for r in records)
    return dict(accounts=len(a),scheduled=sum(r['scheduled'] for r in records),
        original_sales=sum(r['closed'] for r in records),retained_sales=sum(x['sales'] for x in a),
        largest_retained=max(x['sales'] for x in a),gained=sum(x['closed_net']>0 for x in a),
        idle=sum(x['sales']==0 for x in a),improved=sum(y>0 for y in vs_orig),
        above_sol=sum(r['standard'][name]['closed_net']>r['standard']['sol'] for r in records),
        positive_without_best=sum(x['without_best_positive']>0 for x in a),
        random_variable=len(can_choose),above_random=sum(m>0 for m in can_choose),
        median_minus_random_all=exact(median(margins)),median_minus_random_variable=exact(median(can_choose)),
        higher_positive=sum(r['higher'][name]['closed_net']>0 for r in records),
        higher_funded_original_and_filter=len(funded),
        higher_positive_paired=sum(r['higher'][name]['closed_net']>0 for r in funded))
def envelope(records,level):
    books=[(key,r[level]['upper']) for key,r in records.items()]
    options=[(b['best_net'],key) for key,b in books if b['best_count'] is not None]
    peak,key=max(options)
    count,source=max((b['maximum_profitable_count'],k) for k,b in books)
    return dict(at_least_100=len(options),could_profit_at_100=sum(v>0 for v,k in options),
        best_eligible_net=peak,best_eligible_key=key,strict_shortfall=max(0,1-peak),
        maximum_profitable_count=count,maximum_profitable_key=source)
totals={}
for phase in ['validation','later']:
    rows={k:v for k,v in data.items() if k.endswith(phase)}
    strict={k:v for k,v in rows.items() if v['strict']}
    memory=[v for v in rows.values() if v['memory_comparable']]
    totals[phase]=dict(
        canceled=sum(v['canceled'] for v in rows.values()),missing=sum(v['unpriced'] for v in rows.values()),
        exclusions={k:[v['prefix_before_gap'],v['closed']] for k,v in rows.items() if not v['strict']},
        weekly_priced_all=sum(v['standard']['week']['status']=='complete' for v in rows.values()),
        weekly_strict=roll(list(strict.values()),'week'),five_strict=roll(list(strict.values()),'five'),
        five_own_definition=roll(memory,'five'),capacity_halting_originals_all=sum(
            v['higher']['original']['status']=='capacity' for v in rows.values()),
        standard_bound=envelope(strict,'standard'),higher_bound=envelope(strict,'higher'))
assert [x['weekly_strict']['accounts'] for x in totals.values()]==[22,19]
assert [x['five_own_definition']['accounts'] for x in totals.values()]==[24,19]
assert [x['weekly_priced_all'] for x in totals.values()]==[24,23]
assert [x['higher_bound']['best_eligible_net'] for x in totals.values()]==[-195143,-658463]
assert [x['higher_bound']['maximum_profitable_count'] for x in totals.values()]==[94,80]
obj=dict(source_sha256=hashlib.sha256(raw).hexdigest(),phases=totals,
    notes=['Monetary amounts represent changes in microdollars. Median pairs give exact numerator and denominator.',
           'Exclusions list closed sales before the gap, then all closed sales on the recorded calendar.',
           'Weekly and five-trade memory controls differ. No random comparison under higher charges was published.',
           'Higher paired accounts additionally require that the unfiltered fixed-ticket path is affordable.'])
path=here/'Totals-v1.json'
if not path.exists():
    with path.open('x',encoding='utf-8') as f:json.dump(obj,f,indent=2)
assert json.loads(path.read_text(encoding='utf-8'))==obj
print(totals)
