"""Descriptive follow-up on the first five years of payouts. See Challenge.md."""
import json
from hashlib import sha256
from statistics import median
from rebuild import HERE, library, D, ALL, history, simulate, metric_path, cash_round, PAY

prior = json.loads((HERE/'Rebuilt.json').read_text())
_, dates, factors, receipt = library(HERE.parent/'.private'/'12_Industry_Portfolios_CSV.zip')
assert prior['archive'] == receipt
adaptive = [history(factors,i) if i>=13 else None for i in range(len(dates))]
equal = [(ALL,D(1)/12)]*len(dates)
hold = [None]*len(dates)
summary = []
for case in prior['cases']:
    if case['fee_basis_points'] == 0:
        continue
    rate = D(case['fee_basis_points'])/10000
    rule = case['rule']
    strategy = dict(adaptive=adaptive, equal=equal, hold=hold)[rule]
    observations = list(zip(strategy, factors, strict=True))
    observable = 0
    delta = []
    for yr in range(1928,1997):
        i = dates.index(100*yr+1)
        path = observations[i:i+360]
        bal,_ = simulate(path, rate, None)
        _, trigger = metric_path(bal)
        if trigger is None or trigger>300:
            continue
        observable += 1
        paid_balance, paid = simulate(path[:trigger+60], rate, trigger)
        assert len(paid)==60 and bal[trigger]==paid_balance[trigger]
        if all(paid):
            delta.append(paid_balance[-1] - bal[trigger])
    assert len(delta)==case['triggered_pay']['immediate_60']
    assert observable==case['compound']['trigger_by_300']
    summary.append(dict(rule=rule, fee_basis_points=case['fee_basis_points'], observable=observable,
                        all_sixty=len(delta), saved_balance_maintained=sum(x>=0 for x in delta),
                        investment_loss=sum(x+60*PAY<0 for x in delta),
                        median_investment_gain=cash_round(median(delta)+60*PAY),
                        median_balance_change=cash_round(median(delta)),
                        best_balance_change=cash_round(max(delta))))
files = ['Challenge.md', 'Rebuilt.json', 'challenge.py']
report = dict(sha256={s:sha256((HERE/s).read_bytes()).hexdigest() for s in files}, cases=summary)
text = json.dumps(report, indent=2,sort_keys=True)+'\n'
output = HERE/'FiveYears.json'
if output.exists():
    assert output.read_text(encoding='utf-8')==text
else:
    output.write_text(text, encoding='utf-8',newline='\n')
print(text)
