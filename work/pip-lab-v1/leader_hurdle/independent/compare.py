"""Compare independent outputs to the operator's published numbers after both runs."""
import csv
import json
import runpy
import sys
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent
LAB = PARENT.parent
local = runpy.run_path(str(HERE / 'recheck.py'))
sha, load, check, fmt = (local[k] for k in ('sha', 'load', 'check', 'fmt'))
check(sys.version_info[:2] == (3,12), 'use Python 3.12')
own = load(HERE / 'Checks.json')
for name, digest in own['verified_sha256'].items():
    check(sha(HERE / name) == digest, name)
prior = load(PARENT / 'Prior.json')
other = load(PARENT / 'Conditions.json')
check(sha(PARENT / 'Prior.json') == other['hashes'], 'operator receipt')
for name, digest in prior.items():
    path = (LAB / name).resolve()
    check((path.is_relative_to(local['SRC']) or path.parent == PARENT) and sha(path) == digest, name)
check(F(other['requirement']) == local['GOAL'] and other['years_missing'] == own['unobserved'], 'scope')


def table(name):
    with (HERE / name).open(encoding='utf-8', newline='') as file:
        return list(csv.DictReader(file))


roots = {(r['cost'], r['portfolio'], r['solve_for'], r['fixed_pct']): r for r in table('Thresholds.csv')}
segments = {(r['cost'], r['portfolio'], r['year']): F(r['net_balance_usd']) for r in table('Known.csv')
            if r['style'] == 'carry' and r['year'] in ['2022','2025']}
book = local['load_inputs']()[0]
residuals = []
check(len(roots) == 40 and len(segments) == 8 and len(other['cases']) == 4, 'coverage')
for case in other['cases']:
    label = case['charges']
    omit = case['without_top']
    portfolio = 'without_best' if omit else 'basket'
    rate = local['COSTS'][label]
    pair = case['observed_standalone_segments']
    for year, capital in zip(('2022','2025'), pair, strict=True):
        check(F(capital) == round(segments.pop((label, portfolio, year)), 2), (label,portfolio,year))
    peak = F(roots[label, portfolio, 'both', '']['best_fresh_net_pct'])
    check(F(case['best_observed_pct']) == round(peak, 8), 'fresh peak')
    check((F(case['equal']['first_net_pct']) > peak) == case['exceeds_best'], 'inequality')
    for solve, items in [('both', [case['equal']]), ('2023',case['first_given']), ('2016',case['second_given'])]:
        for item in items:
            first, second = F(item['first_net_pct']), F(item['second_net_pct'])
            if solve == 'both':
                check(first == second, 'equal rates')
                fixed, reported = None, first
            elif solve == '2023':
                fixed, reported = first, second
            else:
                fixed, reported = second, first
            key = (label,portfolio,solve,'' if fixed is None else str(fixed))
            row = roots.pop(key)
            check(reported == round(F(row['required_net_pct']), 8), key)
            check(F(item['min_ticket']) == round(F(row['minimum_ticket_usd']), 2), key)
            residual, smallest = local['trial'](book,rate,omit,solve,fixed,reported)
            check(smallest >= 25 and abs(residual) < F(1,100), ('printed precision', key))
            residuals.append(abs(residual))
check(not roots and not segments and len(residuals) == 40, 'incomplete comparison')
report = dict(conditional_rates_and_minima=len(residuals), segment_tails=8, fresh_peak_rates=4,
              direction_checks=4, operator_input_hashes=len(prior),
              max_absolute_residual_usd_operator_printed_rates=fmt(max(residuals), 16),
              sha256={name:sha(HERE / name) for name in
                      ['compare.py','Checks.json','../Prior.json','../Conditions.json']})
(HERE / 'Comparison.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n',
                                     encoding='utf-8', newline='\n')
print(json.dumps(report,indent=2))
