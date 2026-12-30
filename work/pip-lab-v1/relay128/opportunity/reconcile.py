"""Reconcile 24 archived funded histories. No order generation or revised execution."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import json

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
IDEAS = LAB / 'progress50' / 'ideas'
ROUNDS = {24: 47, 48: 61, 72: 59}
END = datetime(2026, 12, 1)
H = timedelta(hours=1)
START = D(8)
getcontext().prec = 50


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def key(row):
    return row['window'], row['feed'], int(row['micro'])


def group(path):
    rows = defaultdict(list)
    for row in read(path):
        rows[key(row)].append(row)
    assert set(rows) == set(product(('full', 'restart'), ('kucoin', 'binance'), (0, 200)))
    return rows


def text(num):
    return format(num.normalize(), 'f')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def threshold(target, cash, fees):
    """Strict hurdle. When cash <= target, this ratio gives equality only."""
    if cash > target:
        return {'already_above': True}
    needed = target - cash
    assert fees > 0
    return dict(already_above=False, gap=text(needed), available=text(fees),
                strictly_possible=fees > needed)


def blocked(scope, sales, cash, daily, passive, less_sale, less_coin):
    tests = [('cash', cash > START), ('daily', cash > daily), ('SOL', cash > passive)]
    if scope == 'full':
        tests.extend([('volume', sales >= 100), ('without_sale', less_sale > START),
                      ('without_coin', less_coin > START)])
    return [label for label, result in tests if not result]


def winner(rows, grouping, field):
    totals = defaultdict(D)
    for r in rows:
        totals[r[grouping]] += r[field]
    maximum = max([D(0), *totals.values()])
    return min((k for k, v in totals.items() if v == maximum and v > 0), default='')


def assess(row, sales, reviews, archive):
    window, feed, micro = key(row)
    hours = int(row['hours'])
    start = datetime(2025 if window == 'full' else 2026, 8, 1)
    fee = D(micro) / 1000000
    daily, passive = D(row['daily']), D(row['passive'])
    assert not archive['problem']
    for item in ('missing', 'unresolved', 'outstanding_debit'):
        assert D(archive[item]) == 0
    assert D(archive['control']) == daily and D(archive['passive']) == passive
    assert len(reviews) == (END - start) // (6 * H)
    statuses = Counter()
    previous_exit = start - H
    cash = START
    rows = []
    for i, review in enumerate(reviews):
        t = start + i * H * 6
        assert review['decision'] == t.strftime('%Y-%m-%dT%H:%MZ')
        status = review['status']
        statuses[status] += 1
        forced = ('blank' if not review['symbol'] else 'busy' if t <= previous_exit
                  else 'late' if t + (hours + 1) * H >= END else None)
        assert (status == forced if forced else status in ('close', 'open', 'bought'))
        if status != 'bought':
            continue
        s = sales[len(rows)]
        assert s['decision'] == review['decision'] and s['symbol'] == review['symbol']
        assert s['entry'] == (t + H).strftime('%Y-%m-%dT%H:%MZ')
        previous_exit = datetime.strptime(s['exit'], '%Y-%m-%dT%H:%MZ')
        due = t + (hours + 1) * H
        assert t + H <= previous_exit <= due < END
        assert s['reason'] == ('time' if previous_exit == due else 'stop')
        q, buy, sell, debit, credit, net, gross = (
            D(s[k]) for k in 'units buy sell debit credit net gross'.split())
        assert min(q, buy, sell, credit) > 0
        assert D('.42') <= q * buy < debit <= D(s['cap']) == min(cash / 10, D('.62'))
        assert debit == q * buy * D('1.001') + fee
        assert credit == q * sell * D('.999') - fee
        assert net == credit - debit
        cash += net
        assert cash == D(s['settled'])
        fixed = 2 * fee
        commission = q * (buy + sell) / 1000
        adjusted = q * (sell - buy)
        assert gross >= adjusted == net + fixed + commission
        rows.append(dict(sale=s['decision'], coin=s['symbol'], month=s['exit'][:7],
                         debit=debit, credit=credit, fixed=fixed, commission=commission,
                         net=net, adjusted=adjusted, gross=gross))

    n = len(rows)
    assert n == len(sales) == int(row['sales']) == int(archive['sales'])
    assert statuses['close'] == int(archive['refused_close'])
    assert statuses['open'] == int(archive['refused_open'])
    stops = sum(s['reason'] == 'stop' for s in sales)
    assert stops == int(row['stops']) == int(archive['stops'])
    assert cash == D(row['cash']) == D(archive['cash']) == D(archive['remaining_cash'])

    def total(field, group=None, omitted=None):
        return sum((r[field] for r in rows if group is None or r[group] != omitted), D(0))

    fixed, comm, adjusted, gross = map(total, ('fixed', 'commission', 'adjusted', 'gross'))
    explicit = fixed + comm
    assert total('debit') == D(row['debit']) and total('credit') - total('debit') == D(row['net'])
    assert fixed == D(row['fixed']) and gross == D(row['gross']) == D(archive['gross'])
    assert gross + START - cash == D(row['cost']) == D(archive['cost'])
    assert adjusted + START == cash + explicit
    omitted = {}
    for group_name, field in [('sale','no_best'), ('coin','no_asset'), ('month','no_month')]:
        drop = winner(rows, group_name, 'net')
        if group_name != 'sale':
            assert drop == row['top' if group_name == 'coin' else 'best_month']
        held = {k: START + total(k, group_name, drop) for k in ('net','adjusted','gross')}
        assert held['net'] == D(row[field])
        retained = held['adjusted'] - held['net']
        assert retained == sum(total(k, group_name, drop) for k in ('fixed', 'commission'))
        # Sensitivity only. The published comparison uses the original net leader.
        changed = winner(rows, group_name, 'adjusted')
        reranked = START + total('adjusted', group_name, changed)
        assert reranked <= held['adjusted']
        omitted[group_name] = dict(removed=drop, remaining=sum(r[group_name] != drop for r in rows),
                                   cash=text(held['net']), explicit=text(retained),
                                   credited=text(held['adjusted']), gross_bound=text(held['gross']),
                                   hurdle=threshold(START, held['net'], retained),
                                   reselected=changed, reselected_cash=text(reranked))

    blocks = {k: blocked(window, n, value, daily, passive, D(omitted['sale'][k]), D(omitted['coin'][k]))
              for k, value in [('cash',cash), ('credited',START+adjusted), ('gross_bound',START+gross)]}
    assert (not blocks['cash']) == bool(int(row['passed']))
    assert set(blocks['gross_bound']) <= set(blocks['credited']) <= set(blocks['cash'])
    return dict(window=window, feed=feed, micro=micro, hours=hours, sales=n, stops=stops,
                statuses=dict(statuses), debit=text(total('debit')), credit=text(total('credit')),
                cash=text(cash), fixed=text(fixed), commission=text(comm), explicit=text(explicit),
                price_effect=text(gross-adjusted), cost=text(gross+START-cash),
                credited=text(cash+explicit), gross_bound=text(START+gross), daily=text(daily),
                passive=text(passive), hurdle=threshold(max(START, daily, passive), cash, explicit),
                excluded=omitted, failed=blocks)


def compare_existing(cases, inputs):
    """Verify the 24h subset against PIP-397. Reuse daily controls from PIP-382."""
    shared = IDEAS.parent / 'costs'
    retained = shared / 'round49' / 'Cases.csv'
    reference = shared / 'round45' / 'Cases.csv'
    inputs.extend([retained, reference])
    archived = {(key(r), r['scope']): r for r in read(retained)}
    controls = {key(r): r for r in read(reference) if r['rule'] == 'daily'}
    assert len(archived) == 32 and len(controls) == 8
    checked = matching = 0
    for c in cases:
        if c['hours'] == 24:
            for scope in ('whole','sale','coin','month'):
                r = archived[key(c), scope]
                case = c if scope == 'whole' else c['excluded'][scope]
                assert int(r['sales']) == case.get('sales', case.get('remaining'))
                assert START + D(r['net']) == D(case['cash'])
                assert D(r['fees']) == D(case['explicit'])
                assert D(r['drag']) == D(case['gross_bound']) - D(case['credited'])
                assert START + D(r['gross']) == D(case['gross_bound'])
                assert D(r['expense']) == D(case['gross_bound']) - D(case['cash'])
                checked += 1
        # Supplemental symmetry check. A partial uniform rebate linearly
        # interpolates the recorded and fully credited margin to the daily rule.
        r = controls[key(c)]
        assert D(r['cash']) == D(c['daily']) and D(r['no_fees']) == D(r['cash']) + D(r['fees'])
        assert D(r['gross_cash']) == START + D(r['gross'])
        assert int(r['missing']) == int(r['unresolved']) == 0
        c['same_rebate_daily'] = r['no_fees']
        c['daily_gross_bound'] = r['gross_cash']
        if c['window'] == 'full':
            if c['hours'] == 24:
                assert D(c['cash']) < D(r['cash']) and D(c['credited']) < D(r['no_fees'])
            if c['hours'] == 48:
                assert D(c['excluded']['coin']['credited']) < START
            if c['hours'] == 72:
                assert c['sales'] < 100
            matching += int(not c['failed']['credited'] and D(c['credited']) > D(r['no_fees']))
    assert checked == 32 and matching == 0
    return dict(PIP397_24h_rows_matched=checked, PIP382_daily_controls=len(controls),
                full_passes_if_daily_also_credited=matching)


def reconcile():
    duration = IDEAS / 'round61' / 'Durations.csv'
    rows = read(duration)
    assert len(rows) == len({(*key(r), int(r['hours'])) for r in rows}) == 24
    inputs = [duration]
    cases = []
    for hours, number in ROUNDS.items():
        folder = IDEAS / f'round{number}'
        inputs.extend(folder / file for file in
                      ('Sales.csv', 'Reviews.csv', 'Accounts.csv', 'Plan.md', 'Release.json'))
        sales, reviews, accounts = (group(folder / f'{name}.csv') for name in ('Sales','Reviews','Accounts'))
        for row in rows:
            if int(row['hours']) == hours:
                k = key(row)
                account, = accounts[k]
                cases.append(assess(row, sales[k], reviews[k], account))
    assert len(cases) == 24
    shared = compare_existing(cases, inputs)
    result = {}
    for mode in ('cash', 'credited', 'gross_bound'):
        result[mode] = {name: dict(accounts=len(part),
                                    above_cash=sum(D(x[mode]) > START for x in part),
                                    passed=sum(not x['failed'][mode] for x in part),
                                    blockers=dict(Counter(b for x in part for b in x['failed'][mode])))
                        for name in ('full','restart') for part in [[x for x in cases if x['window']==name]]}
    statuses = sum((Counter(x['statuses']) for x in cases), Counter())
    assert statuses['bought'] == sum(x['sales'] for x in cases)
    return dict(task='PIP-442', historical_only=True, new_sales=0, eligible=False, reuse=shared,
                sources={p.relative_to(LAB).as_posix(): digest(p) for p in inputs},
                reviews=statuses.total(), review_counts=dict(statuses), unresolved=0, missing=0,
                pending_debit='0', summary=result, cases=cases)


if __name__ == '__main__':
    print(json.dumps(reconcile(), indent=2, sort_keys=True))
