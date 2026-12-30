"""Independent comparison of ex ante stock allocations for the exploratory extension.

The original decimal accounting program remains unchanged. Only statistics leave memory.
"""
from hashlib import sha256
from itertools import combinations
import json
from statistics import median
from rebuild import ALL, D, HERE, cash_round, history, library, metric_path, simulate


def read_original():
    prior = json.loads((HERE/'Rebuilt.json').read_text())
    for filename, hash_hex in prior['readers'].items():
        assert sha256((HERE/filename).read_bytes()).hexdigest() == hash_hex
    _, calendar, factors, receipt = library(HERE.parent/'.private'/'12_Industry_Portfolios_CSV.zip')
    assert receipt == prior['archive']
    return calendar, factors, prior


def trajectories(factors):
    adaptive = []
    matched = []
    fixed = []
    for t in range(len(factors)):
        pick = history(factors,t) if t>=13 else ((),D(0))
        selected, portion = pick
        risk = len(selected) * portion
        spread = (ALL, risk/12) if risk else ((),D(0))
        assert abs(len(spread[0])*spread[1] - risk) < D('1e-30')
        assert D(0) <= risk <= 1
        adaptive.append((pick,factors[t]))
        matched.append((spread,factors[t]))
        fixed.append(((ALL, D(1)/16), factors[t]))
    return dict(adaptive=adaptive, same=matched, constant=fixed)


def results(dates, observations, fee):
    data = []
    for yr in range(1928, 1997):
        i = dates.index(yr*100+1)
        window = observations[i:i+360]
        assert dates[i+359] == (yr+29)*100+12
        compounded, _ = simulate(window, fee, None)
        max_dd, _ = metric_path(compounded)
        spending, paid = simulate(window, fee, 240)
        assert len(paid)==120 and compounded[:241]==spending[:241]
        data.append((compounded[-1],max_dd,sum(paid),spending[-1],spending[240]))
    return data


def summary(data):
    compound, decline, paid, terminal, waiting = zip(*data, strict=True)
    return dict(starts=len(data), median_terminal=cash_round(median(compound)),
                median_drawdown_fraction=round(float(median(decline)),10),
                worst_drawdown_fraction=round(float(max(decline)),10),
                all_payments=paid.count(120), median_payments=median(paid),
                kept_wait_wealth=sum(n==120 and f>=w for n,f,w in zip(paid,terminal,waiting)),
                median_spending_terminal=cash_round(median(terminal)))


def paired(a,b):
    """Return number of starts with strict advantage, and shared complete payment successes."""
    paired_data = list(zip(a,b,strict=True))
    return dict(higher_terminal=sum(x[0]>y[0] for x,y in paired_data),
                shallower_drawdown=sum(x[1]<y[1] for x,y in paired_data),
                more_months_paid=sum(x[2]>y[2] for x,y in paired_data),
                only_first_paid_all=sum(x[2]==120>y[2] for x,y in paired_data),
                only_second_paid_all=sum(x[2]<120==y[2] for x,y in paired_data),
                both_paid_all=sum(x[2]==y[2]==120 for x,y in paired_data),
                median_terminal_difference=cash_round(median(x[0]-y[0] for x,y in paired_data)))


if __name__ == '__main__':
    dates, factors, prior = read_original()
    plans = trajectories(factors)
    output = dict(hashes={f:sha256((HERE/f).read_bytes()).hexdigest() for f in
                          ['exposure.py','../exposure/Plan.md','Rebuilt.json']}, checks=0, cases={})
    for bps in (20,50,0):
        cases = {rule:results(dates, plan, D(bps)/10000) for rule,plan in plans.items()}
        output['cases'][bps] = entry = {rule:summary(case) for rule,case in cases.items()}
        reference, = [item for item in prior['cases'] if item['rule']=='adaptive' and item['fee_basis_points']==bps]
        check = entry['adaptive']
        pairs = ((check['median_terminal'],reference['compound']['terminal_median']),
                 (check['median_drawdown_fraction'],reference['compound']['median_drawdown_fraction']),
                 (check['worst_drawdown_fraction'],reference['compound']['worst_drawdown_fraction']),
                 (check['all_payments'],reference['wait_240']['full_120']),
                 (check['kept_wait_wealth'],reference['wait_240']['full_120_and_retained']),
                 (check['median_spending_terminal'],reference['wait_240']['median_terminal']))
        for x,y in pairs:
            assert x==y
            output['checks'] += 1
        for first, second in combinations(plans, 2):
            entry[first+'_vs_'+second] = paired(cases[first], cases[second])
    file = HERE/'Exposure.json'
    result = json.dumps(output,indent=2,sort_keys=True)+'\n'
    if file.exists():
        assert file.read_text(encoding='utf-8')==result
    else:
        file.write_text(result,encoding='utf-8',newline='\n')
    print(result)
