"""Read-only replay of frozen study, independent checks and reported amounts."""
import runpy, subprocess, sys
from decimal import Decimal as D
from pathlib import Path

BASE = Path(__file__).resolve().parent
if sys.version_info[:2] != (3,12) or not __debug__:
    raise ValueError('Use Python 3.12 without optimization')
for script in ('study.py','independent/review.py','independent/extra.py'):
    subprocess.run([sys.executable,'-B','-I','-S',str(BASE/script)],cwd=BASE,check=True,stdout=subprocess.PIPE)
    print(script, 'passed')
s = runpy.run_path(str(BASE/'study.py'))
tables, results = s['score']()
_, book = s['load']()
evidence = s['get_json']('independent/Match.json')['results']
details = s['get_json']('independent/Additional.json')
print('Reproduced',details['total_rows'],'rows,',details['total_fields_excluding_keys'],'non-key fields.')


def check(left, right):
    assert abs(D(left)-D(right)) <= D('.005'), (left,right)


for cost, choices in results.items():
    for rule, report in choices.items():
        comparison = evidence[rule+'/'+cost]
        check(report['end'], comparison['final'])
        for policy in ('available', 'surplus'):
            case = report[policy]
            assert case['count'] == comparison[policy]['bills']
            assert case['first_miss'] == comparison[policy]['first_miss']
            check(case['end'], comparison[policy]['final'])
            flows = [r for r in tables['Bills'] if (r['cost'],r['rule'],r['policy']) == (cost,rule,policy)]
            earned = sum(r['end']-r['investable'] for r in flows)
            check(case['paid']+case['end']-case['savings'], earned)
            check(earned, comparison[policy]['investment_profit'])
            if cost=='standard' and rule=='three':
                print(policy, f"payments {case['paid']:.2f}, investment gains during spending {earned:.2f}, "
                      f"savings used {case['savings']-case['end']:.2f}")
        cap = comparison['restoration_ceiling']
        savings = report['available']['savings']
        for increase,key in [(D('0'),'end'),(D('.01'),'end_plus_one_cent')]:
            balance = savings
            for y in range(2021,2026):
                balance -= 12*(D(cap['monthly'])+increase)
                assert balance >= 0
                balance = s['year_result'](book,y,rule,cost,balance)[0]
            check(balance, cap[key])
            assert (balance >= savings) == (increase == 0)

def primary(row):
    return row['rule']=='three' and row['cost']=='standard'


years = [r for r in tables['Annual'] if primary(r) and r['mode']=='carry']
exposures = [r for r in tables['Positions'] if primary(r) and r['mode']=='carry']
exclusions = [r['omitted'] for r in tables['EachIssuer'] if primary(r) and r['end']<520000]
assert sorted(exclusions) == ['AMD','NVDA']
assert len(exposures) == 30 and len(set(r['ticker'] for r in exposures)) == 27
assert sum(r['gain']<0 for r in exposures)==8
assert all(r['high']<88000 for r in tables['Annual'] if r['mode']=='fresh')
assert [r['year'] for r in years if r['hit']] == [2020,2024,2025]
assert all(r['high'] < 40000+48000*(r['year']-2015) for r in years[:-1])
assert years[-1]['low'] > 520000
for rule in s['STOCK']:
    bad = [r['year'] for r in tables['Withhold'] if r['cost']=='standard' and r['rule']==rule and r['end'] is None]
    assert bad == ([2017,2018,2022,2024] if rule=='five_or_three' else [2018,2024])
late = (years[-1]['end']-years[-3]['end'])/(years[-1]['end']-40000)
print(f"Through 2023 {years[-3]['end']:.2f}, average gain {(years[-3]['end']-40000)/96:.2f} per month. "
      f"2024-25 contribution {100*late:.2f}%.")
print('Verified the separate three-name study. No real executions or bills observed.')
