"""Post-freeze comparison. Never import the lead's implementation."""
import csv
from collections import Counter, defaultdict
from decimal import Decimal as D
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import DATA, HERE, digest, load, require
from reference import COSTS, SCHEMAS, dump, inspect_inputs

PARENT = HERE.parent
KEYS = {'Accounts': ('strategy','cost'), 'Months': ('strategy','cost','month'),
        'Starts': ('strategy','cost','start'), 'Daily': ('date',),
        'Trades': ('strategy','cost','entered','sold')}
FLOATS = set('cash net turnover fees drawdown opening closing daily_min daily_max'.split())


def read(path):
    with path.open('r', encoding='ascii', newline='') as src:
        return list(csv.DictReader(src))


def indexed(rows, name):
    mapping = {tuple(row[k] for k in KEYS[name]): row for row in rows}
    require(len(mapping) == len(rows) and len(rows) > 0, 'key duplicates ' + name)
    return mapping


def compare(name, expected, supplied, control=False):
    def keep(row):
        return row['strategy'] == 'spy' and row.get('mode','retain') == 'retain'
    rows = indexed([r for r in expected if not control or keep(r)], name)
    others = indexed([r for r in supplied if not control or keep(r)], name)
    require(rows.keys() == others.keys(), 'unmatched keys ' + name)
    maximum = defaultdict(lambda: D(0))
    headers = set(SCHEMAS[name].split(','))
    if control:
        headers -= {'blocked','exposed'}
    for key, row in rows.items():
        other = others[key]
        for k in headers:
            if k in FLOATS:
                delta = abs(D(row[k]) - D(other[k]))
                require(delta <= D('1e-12' if k == 'drawdown' else '0.00001'), f'wrong {key} {k}')
                maximum[k] = max(delta, maximum[k])
            else:
                require(row[k] == other[k], f'wrong {key} {k}')
    return dict(rows=len(rows), fields=len(rows)*len(headers),
                max_abs={k: str(d) for k, d in maximum.items()})


def benchmark_review(tables, info, primary):
    days, values, panel = load()
    daily = tables['Daily']
    require(primary['as_of'] == str(days[-1]) and primary['prior'] == str(days[-2]), 'archive end')
    require(primary['sessions'] == panel['sessions'] and primary['above'] == info['last_above'], 'archive counts')
    require(primary['excluded_blank_dates'] == panel['off_calendar_empty'] and
            sorted(primary['unavailable']) == panel['missing_columns'], 'column or date gap')
    require(primary['valid_breadth_sessions'] == sum(row['above'] != '' for row in daily), 'warmup')
    mapped = {'^GSPC':'SPY','^RUT':'IWM','^DJI':'SPY','^IXIC':'QQQ'}
    require(len(primary['indexes']) == 4, 'index count')
    for r in primary['indexes']:
        k = r['symbol']
        obs = info['final_changes'][k]
        require(r['first'] == str(days[0]) and r['last'] == str(days[-1])
                and r['observations'] == r['paired_sessions'] == len(days)
                and r['paired_changes'] == len(days)-1 and not r['missing'], 'coverage')
        for dest, key in [('day_pct','day'), ('days21_pct','sessions_21'), ('vs_ma200_pct','mean_distance')]:
            require(abs(r[dest]-100*obs[key]) <= .00000051, 'derived percentages ' + k)
        require(r['above'] == (daily[-1][k]=='1') and r['comparator'] == mapped[k], 'benchmark status')
        same = None
        if k in ('^GSPC', '^RUT'):
            def direction(v):
                return [(y>x) - (y<x) for x, y in zip(v,v[1:])]
            same = sum(a==b for a,b in zip(direction(values[k]), direction(values[mapped[k]])))
        require(same == r['same_direction'], 'direction count')
    test = primary['test']
    observed = Counter(int(daily[i-1]['above']) for i in range(1, len(days))
                       if '2016-01-04' <= str(days[i]) <= '2026-06-30')
    require([observed[i] for i in range(5)] == test['counts_by_prior_above'], 'prior signals')
    require(test['sessions'] == info['historical_session_count'] == sum(observed.values()), 'period')
    require(test['capital'] == test['cash_control'] == 40000 and
            test['unpriced_simulated_exits'] == test['withdrawals'] == test['confirmed_fills'] == 0, 'scope')
    checked = 0
    for cost in COSTS:
        for who in ['breadth', 'spy']:
            result = test[cost][who]
            def select(table, name=who):
                return [r for r in tables[table] if r['strategy']==name and r['cost']==cost]
            ac = select('Accounts')[0]
            trade = select('Trades')
            months = select('Months')
            starts = select('Starts')
            passive = {r['start']:D(r['cash']) for r in select('Starts','spy')}
            jan = [r for r in starts if r['start'].endswith('-01')]
            weak = min(months, key=lambda r:D(r['net']))
            med = median(D(r['cash']) for r in starts)
            best = max(starts, key=lambda r:D(r['cash']))
            low = min(starts, key=lambda r:D(r['cash']))
            most = max(trade, key=lambda r:D(r['net']))
            skip = D(str(info['skip_best'][cost]['remaining_cash'])) if who=='breadth' else D(40000)
            def as_cents(x):
                return round(float(x), 2)
            def winners(group):
                return sum(D(r['cash']) > passive[r['start']] for r in group)
            preview = {k:int(ac[k]) for k in ['closures','exposed','blocked','loss_months','goal_months']}
            preview.update({k:as_cents(ac[k]) for k in ['cash','net','fees','turnover']})
            midpoint = D(months[59]['closing'])
            preview.update(drawdown_pct=round(float(ac['drawdown'])*100,6),
                           winning_closures=sum(D(r['net'])>0 for r in trade),
                           monthly_average=as_cents(D(ac['net'])/len(months)),
                           worst_month=weak['month'], worst_net=as_cents(weak['net']),
                           first_12=as_cents(months[11]['closing']), first_16=as_cents(months[15]['closing']),
                           early_net=as_cents(midpoint-40000), later_net=as_cents(D(ac['cash'])-midpoint),
                           early_pct=round(float((midpoint/40000-1)*100),6),
                           later_pct=round(float((D(ac['cash'])/midpoint-1)*100),6),
                           annual_starts=len(starts), annual_target_hits=sum(D(r['cash'])>=88000 for r in starts),
                           annual_loss_years=sum(D(r['cash'])<40000 for r in starts),
                           annual_win_vs_spy=winners(starts),
                           annual_target_and_beat_spy=winners([r for r in starts if D(r['cash'])>=88000]),
                           january_starts=len(jan), january_hits=sum(D(r['cash'])>=88000 for r in jan),
                           january_win_vs_spy=winners(jan), best_annual_start=best['start'],
                           best_annual_cash=as_cents(best['cash']), median_annual_cash=as_cents(med),
                           worst_annual_start=low['start'], worst_annual_cash=as_cents(low['cash']),
                           strongest_skipped=dict(entered=most['entered'], sold=most['sold'],
                                                  net=as_cents(most['net']), without_cash=as_cents(skip)))
            for k,v in preview.items():
                require(v == result[k], f'summary mismatch {cost} {who} {k}')
                checked += 1
    return checked


def main():
    frozen = json.loads((HERE/'Frozen.json').read_bytes())
    require(inspect_inputs() == {k:v for k,v in frozen.items() if k != 'utc'}, 'changed independent sources')
    primary = json.loads((PARENT/'Receipt.json').read_bytes())
    require(digest(PARENT/'study.py') == primary['script'] and digest(PARENT/'Seal.json') == primary['protocol'], 'changed primary')
    independent = json.loads((HERE/'Independent.json').read_bytes())
    require(digest(HERE/'Frozen.json') == independent['frozen_sha256'], 'changed independent freeze')
    old = DATA / 'results'
    anchor = json.loads((old/'Evidence.json').read_bytes())['digests']
    require(digest(old/'Evidence.json') == json.loads((DATA/'Checked.json').read_bytes())['evidence'], 'changed PIP-241')
    reconciled = dict(primary={}, controls={})
    rows = {}
    for name in SCHEMAS:
        csvfile = name + '.csv'
        require(digest(HERE/csvfile) == independent['files'][name]['sha256'], 'changed independent result')
        require(digest(PARENT/csvfile) == primary['outputs'][csvfile], 'changed primary result')
        rows[name] = read(HERE/csvfile)
        reconciled['primary'][name] = compare(name, rows[name], read(PARENT/csvfile))
        if name in ('Accounts','Starts','Months'):
            require(digest(old/csvfile) == anchor[csvfile], 'changed control')
            reconciled['controls'][name] = compare(name, rows[name], read(old/csvfile), control=True)
    require(digest(PARENT/'Summary.json') == primary['outputs']['Summary.json'], 'changed summary')
    reconciled['summary_items'] = benchmark_review(rows, independent, json.loads((PARENT/'Summary.json').read_bytes()))
    for group in ['primary','controls']:
        reconciled[group+'_fields'] = sum(t['fields'] for t in reconciled[group].values())
    reconciled['sha256'] = {name: digest(HERE/name) for name in [
        'reconcile.py','Independent.json','../Receipt.json','../../../multi_asset/results/Evidence.json']}
    print('reconciliation', dump('Agreement.json', reconciled))
    print(reconciled['primary_fields'], 'primary fields', reconciled['controls_fields'], 'control fields')


if __name__ == '__main__':
    main()
