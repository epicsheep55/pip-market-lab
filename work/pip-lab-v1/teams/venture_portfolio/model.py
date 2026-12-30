"""PIP-265. Local-only deterministic conditional scenarios. Python 3.12, no packages."""
import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from math import floor, isfinite, isclose
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / 'multi_asset'
assert sys.version_info[:2] == (3, 12)

def sha(path):
    return sha256(path.read_bytes()).hexdigest()

SOURCE = ARCHIVE / 'Adjusted.csv'
assert sha(SOURCE) == '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
assert sha(HERE / 'Plan.md') == 'f76b24faf08fccf56d4f710fd36724561ac64ef6749bfcca3ec9b8ef8c493042'
CASES = {
    'clean': (0, 1, 0, 0, .0005),
    'friction': (.02, .5, 1, .2, .0005),
    'stress': (.05, .25, 2, .25, .002)
}
CHECKS = (12, 16, 60, 84, 120, 126)
PROBES = ((0,0), (1,1), (1,10), (1,100), (1,1000), (10,10))
HORIZONS = [(m,m) for m in CHECKS[:-1]] + [(m,126) for m in (60,84,120)]

def archive():
    history = {}
    previous = ''
    with SOURCE.open(encoding='ascii', newline='') as stream:
        for row in csv.DictReader(stream):
            date, price = row['Date'], float(row['SPY'])
            assert date > previous and isfinite(price) and price > 0
            previous = date
            if '2016-01' <= date[:7] <= '2026-06':
                history.setdefault(date[:7], []).append((date, price))
    assert list(history) == [f'{2016+i//12}-{1+i%12:02}' for i in range(126)]
    return list(history.values())

def proceeds(case, G):
    fee, ownership, priority, carry, _ = CASES[case]
    bought = 400 * (1-fee)
    gross = bought * ownership * max(0, G-priority)
    taken = carry * max(0, gross-bought)
    return gross - taken, taken

def single_hurdle(case, receipt):
    if not receipt:
        return 0
    fee, ownership, priority, carry, _ = CASES[case]
    bought = 400 * (1-fee)
    gross = receipt if receipt <= bought else bought + (receipt-bought)/(1-carry)
    return priority + gross / (bought*ownership)

def path(blocks, case, initial, mode='cash', end=0, survivors=0, G=0):
    """The private cost is recognized once, when all checks resolve."""
    fee, _, _, _, rate = CASES[case]
    private = 40000 - initial
    assert private in (0, 4000)
    shares, pocket, costs, prev = 0, initial, 0, initial
    ledger = []
    price = lambda q, value: q * value * (1-rate) - 1
    for m, series in enumerate(blocks, 1):
        buy = 0
        if m == 1 or (mode == 'reinvest' and m == end+1 and pocket > 0):
            assert pocket > 1
            buy = (pocket-1)/(1+rate)
            shares += buy / series[0][1]
            costs += 1+buy*rate
            pocket = 0
        resolved = end == m
        receipt = survivors * proceeds(case, G)[0] if resolved else 0
        pocket += receipt
        liquid = price(shares, series[-1][1]) + pocket
        public_change = liquid-prev-receipt
        private_gain = receipt-private if resolved else 0
        ledger.append(dict(month=m, close=series[-1][0], open_liquid=prev,
                   buy_gross=buy, cash=pocket, private_open=10 if private and m<end else 0,
                   private_receipt=receipt, private_gain_recognized=private_gain,
                   spy_change=public_change, recognized_change=public_change+private_gain,
                   liquid=liquid, cost_if_sold=costs+1+rate*shares*series[-1][1]))
        prev = liquid
    received = sum(r['private_receipt'] for r in ledger)
    failed = 0 if not private or end > len(ledger) else 10 - (survivors if received > 0 else 0)
    open_count = ledger[-1]['private_open']
    changes = [r['recognized_change'] for r in ledger]
    assert isclose(sum(changes), prev-(initial if open_count else 40000), abs_tol=.000001)
    assert len([r for r in ledger if r['private_receipt'] > 0]) == int(received > 0)
    return dict(received=received, total_terminal=prev, net_gain=None if open_count else prev-40000,
        private_open=open_count, failed=failed, negative_months=sum(v<0 for v in changes),
        worst=min(changes), months_4k=sum(v>=4000 for v in changes), receipt_months=int(received>0),
        checks=floor(max(0, prev-40000)/4000), spy_costs=ledger[-1]['cost_if_sold'],
        entry_charges=private*fee, carry=survivors*proceeds(case,G)[1] if received else 0), ledger

def measure(out, ledger, spy):
    out['vs_spy'] = ledger[-1]['liquid'] - spy[-1]['liquid']
    for m in CHECKS:
        available = m <= len(ledger)
        out[f'liquid_{m}'] = ledger[m-1]['liquid'] if available else None
        out[f'vs_spy_{m}'] = ledger[m-1]['liquid'] - spy[m-1]['liquid'] if available else None
    return out

def hurdles(blocks, case, spy):
    rate = CASES[case][-1]
    _, base = path(blocks, case, 36000, end=144)
    for m, n in HORIZONS:
        targets = dict(spy=spy[n-1]['liquid'], average=40000+4000*n, capital4=1200000, capital3=1600000)
        for target, goal in targets.items():
            short = max(goal-base[n-1]['liquid'], 0)
            receipt = short
            if short and n > m:
                # The original fund position is already paying the fixed exit charge.
                receipt = 1 + short * (1+rate)/(1-rate) * blocks[m][0][1]/blocks[n-1][-1][1]
            G = single_hurdle(case, receipt)
            check, _ = path(blocks[:n], case, 36000, 'reinvest', m, 1, G)
            assert isclose(check['total_terminal'], max(goal,base[n-1]['liquid']), abs_tol=1e-6)
            yield dict(case=case, exit_month=m, end_month=n, target=target, required_G=G,
                       required_receipt=receipt, goal=goal)

def to_csv(rows):
    out = StringIO(newline='')
    table = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator='\n')
    table.writeheader()
    table.writerows(rows)
    return out.getvalue().encode('ascii')

def to_json(data):
    return (json.dumps(data, ensure_ascii=True, indent=2, allow_nan=False)+'\n').encode('ascii')

def produce():
    all_months = archive()
    windows = dict(all=all_months, early=all_months[:60], late=all_months[60:120])
    rows, targets, controls, selected = [], [], [], []
    evidence = ARCHIVE / 'results' / 'Accounts.csv'
    with evidence.open(encoding='utf-8-sig',newline='') as stream:
        known = {r['cost']:r for r in csv.DictReader(stream) if r['strategy']=='spy' and r['mode']=='retain'}
    for calendar, blocks in windows.items():
        cash = dict(calendar=calendar, control='cash', months=len(blocks), total_terminal=40000,
                    net_gain=0, negative_months=0, worst=0, months_4k=0, checks=0, spy_costs=0)
        controls.append(cash)
        for case in CASES:
            control, spy = path(blocks, case, 40000)
            risk = 'stress' if case == 'stress' else 'standard'
            if case != 'clean':
                controls.append({**cash, 'control':'spy_'+risk, **{k:v for k,v in control.items() if k in cash}})
            if calendar == 'all':
                assert isclose(control['total_terminal'],float(known[risk]['cash']), abs_tol=1e-6)
                assert isclose(control['spy_costs'],float(known[risk]['fees']), abs_tol=1e-6)
                targets.extend(hurdles(blocks, case, spy))
            for end in ((60,84,120,144) if calendar == 'all' else (60,)):
                for winners, G in PROBES:
                    for mode in ('cash','reinvest'):
                        result, ledger = path(blocks,case,36000,mode,end,winners,G)
                        key = dict(calendar=calendar,case=case,mode=mode,exit_month=end,winners=winners,G=G)
                        rows.append({**key, **measure(result,ledger,spy)})
                        if tuple(key.values()) == ('all','friction','reinvest',84,1,100):
                            selected = [dict(**r, spy_control=v['liquid'], spy_control_change=v['spy_change'],
                                 gap_to_control=r['liquid']-v['liquid']) for r,v in zip(ledger,spy,strict=True)]
    assert (len(rows),len(targets),len(selected),len(controls)) == (216,96,126,9)
    datasets = {'Scenarios.csv':to_csv(rows), 'Controls.csv':to_csv(controls), 'Hurdles.csv':to_csv(targets),
                'Months.csv':to_csv(selected)}
    def choose(G, when=84, case='friction', mode='reinvest'):
        return next(r for r in rows if r['calendar']=='all' and r['case']==case and r['mode']==mode
                    and r['exit_month']==when and r['winners']==int(G>0) and r['G']==G)
    def small(row):
        return {k:round(row[k],2) if isinstance(row[k],float) else row[k] for k in
                ('received','total_terminal','vs_spy','private_open','checks')}
    key = choose(100)
    summary = dict(id='PIP-265', version=1, scope='Conditional examples only. No investment access or approval.',
        calendar='Jan 2016 through Jun 2026', currency='USD nominal, before tax and FX',
        opening=40000, liquid_budget=36000, startup_count=10, per_startup_budget=400,
        assumption='All except one lost, company equity G=100, month 84, friction terms, reinvest next month',
        cash=40000, spy=round(controls[1]['total_terminal'],2), one_100=small(key),
        no_winner=small(choose(0)), one_100_hold_cash=small(choose(100,mode='cash')),
        one_100_stress=small(choose(100,case='stress')), one_1000=small(choose(1000)),
        exit_after_end_liquid_only=small(choose(100,144)),
        months_with_positive_private_receipts=key['receipt_months'],
        cumulative_goal=544000, one_survivor_required_G_for_month_84_exit_reinvested_to_126={
            r['target']: round(r['required_G'],4) for r in targets if r['case']=='friction'
            and r['exit_month']==84 and r['end_month']==126},
        no_real_startup_prices=True, empirical_startup_trials=0, orders=0,
        counts=dict(conditional_rows=len(rows),hurdles=len(targets),controls=len(controls),ledger=len(selected)),
        verdict='No evidence of dependable $4,000 monthly cash. An assumed exceptional exit may beat SPY.')
    datasets['Summary.json'] = to_json(summary)
    datasets['Receipt.json'] = to_json(dict(sha256={
        'Plan.md':sha(HERE/'Plan.md'), 'model.py':sha(Path(__file__)), '../../multi_asset/Adjusted.csv':sha(SOURCE),
        '../../multi_asset/results/Accounts.csv':sha(evidence),
        **{k:sha256(v).hexdigest() for k,v in datasets.items()}},
        spy_sessions=sum(map(len,all_months)),first=all_months[0][0][0],last=all_months[-1][-1][0],
        missing_spy_sessions=0,private_prices_observed=0,unresolved_cases=sum(r['private_open']>0 for r in rows)))
    return datasets

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('write','verify'))
    args = parser.parse_args()
    for name, payload in produce().items():
        p = HERE/name
        if args.action == 'write':
            p.write_bytes(payload)
        assert p.read_bytes() == payload, name
        print(f'{name} verified')
