"""PIP-442. Read the closed ledgers only. Running this file verifies Result.json."""
import csv
import hashlib
import io
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
IDEAS = HERE.parents[2] / 'progress50/ideas'
BOOKS = {24: 'round47', 48: 'round61', 72: 'round59'}
START = D(8)
HOUR = timedelta(hours=1)
END = datetime.fromisoformat('2026-12-01T00:00Z')
MONTHS = [f'{y}-{m:02d}' for y in (2025, 2026) for m in range(1, 13)
          if (2025, 8) <= (y, m) <= (2026, 11)]
CASES = list(product(('full', 'restart'), ('kucoin', 'binance'), ('0', '200')))


def identity(row):
    return row['window'], row['feed'], row['micro']


def require(ok, where):
    if not ok:
        raise ValueError(f'PIP-442 month mismatch at {where}')


def best(values):
    peak = max([D(0)] + list(values.values()))
    return min((m for m, v in values.items() if v == peak and v > 0), default='')


def examine(hours, key, sales, months, account, reference):
    window, feed, micro = key
    expected = MONTHS if window == 'full' else MONTHS[-4:]
    require([m['month'] for m in months] == expected, key)
    require(len(sales) == int(account['sales']) == int(reference['sales']), key)
    require(not account['problem'] and all(D(account[c]) == 0 for c in
            ('missing', 'unresolved', 'outstanding_debit')), key)
    prefix = 'new_' if hours == 24 else 'delayed_'
    fixed = D(micro) / 1_000_000
    original = {m: D(0) for m in expected}
    rebate = original.copy()
    credited = original.copy()
    cross = original.copy()
    counts = defaultdict(int)
    stops = defaultdict(int)
    cash = START
    debit_sum = D(0)
    previous = datetime.fromisoformat(expected[0] + '-01T00:00Z') - HOUR
    for r in sales:
        decision, entry, exit_time = map(datetime.fromisoformat, (r['decision'], r['entry'], r['exit']))
        require(all(r[k].endswith(':00Z') for k in ('decision', 'entry', 'exit')), r['decision'])
        expiry = entry + hours * HOUR
        require(previous < decision and entry == decision + HOUR and
                entry <= exit_time <= expiry < END, r['decision'])
        require(r['reason'] == ('time' if exit_time == expiry else 'stop'), r['decision'])
        previous = exit_time
        bought, sold, units = map(D, (r['buy'], r['sell'], r['units']))
        debit, credit, net = map(D, (r['debit'], r['credit'], r['net']))
        require(min(bought, sold, units) > 0 and debit <= min(D('.62'), cash / 10), r['decision'])
        require(debit == units * bought * D('1.001') + fixed and
                credit == units * sold * D('.999') - fixed and net == credit - debit, r['decision'])
        paid = (bought + sold) * units / 1000 + 2 * fixed
        require(net + paid == units * (sold - bought), r['decision'])
        cash += net
        debit_sum += debit
        require(cash == D(r['settled']), r['exit'])
        m = r['exit'][:7]
        if r['entry'][:7] != m:
            cross[m] += debit
        counts[m] += 1
        stops[m] += int(r['reason'] == 'stop')
        original[m] += net
        rebate[m] += paid
        credited[m] += units * (sold - bought)
    require(cash == D(reference['cash']) == D(account['cash']) == START + sum(original.values()), key)
    require(debit_sum == D(reference['debit']) and sum(stops.values()) == int(reference['stops']), key)
    require(sum(rebate.values()) <= D(reference['cost']) and
            sum(credited.values()) == cash - START + sum(rebate.values()), key)
    top = best(original)
    require(top == reference['best_month'] and original.get(top, 0) == D(reference['month_net']), key)
    no_month = START + sum(v for m, v in original.items() if m != top)
    kept = sum(v for m, v in rebate.items() if m != top)
    retained = START + sum(v for m, v in credited.items() if m != top)
    require(no_month == D(reference['no_month']) and no_month + kept == retained, key)
    calendar = []
    for i, month in enumerate(months):
        m = month['month']
        out = cross[expected[i+1]] if i + 1 < len(expected) else D(0)
        require(counts[m] == int(month[prefix + 'sales']) and
                original[m] == D(month[prefix + 'net']) and
                cross[m] == D(month[prefix + 'debit_in']) and
                out == D(month[prefix + 'debit_out']), (key, m))
        require(original[m] + rebate[m] == credited[m], (key, m))
        calendar.append([m, counts[m], stops[m], cross[m], original[m], rebate[m], credited[m]])
    require(sum(not counts[m] for m in expected) == int(reference['empty_months']), key)
    worst = min(credited, key=credited.get)
    return dict(window=window, feed=feed, micro=int(micro), hours=hours,
                original_negative=sum(v < 0 for v in original.values()),
                credited_negative=sum(v < 0 for v in credited.values()),
                credited_flat=sum(v == 0 for v in credited.values()),
                credited_worst=worst, worst_net=credited[worst],
                original_peak=top, credited_peak=best(credited), original_less_peak=no_month,
                retained_rebate=kept, credited_less_original_peak=retained,
                credited_all=cash + sum(rebate.values()), calendar=calendar)


def summary(rows):
    return dict(accounts=len(rows), account_months=sum(len(r['calendar']) for r in rows),
                sale_rows=sum(x[1] for r in rows for x in r['calendar']),
                cross_month_sales=sum(x[3] > 0 for r in rows for x in r['calendar']),
                original_losses=sum(r['original_negative'] for r in rows),
                credited_losses=sum(r['credited_negative'] for r in rows),
                credited_flat=sum(r['credited_flat'] for r in rows),
                accounts_with_remaining_loss=sum(r['credited_negative'] > 0 for r in rows),
                original_less_peak_at_or_below_start=sum(r['original_less_peak'] <= START for r in rows),
                credited_less_original_peak_at_or_below_start=sum(r['credited_less_original_peak'] <= START for r in rows),
                peak_changes=sum(r['credited_peak'] != r['original_peak'] for r in rows),
                original_peak_counts={m: sum(r['original_peak'] == m for r in rows)
                                      for m in sorted({r['original_peak'] for r in rows})},
                min_credited_less_peak=min(r['credited_less_original_peak'] for r in rows),
                max_credited_less_peak=max(r['credited_less_original_peak'] for r in rows),
                common_negative_months=sorted(set.intersection(*[
                    {x[0] for x in r['calendar'] if x[-1] < 0} for r in rows])))


def build():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    pins = {}

    def source(folder, name):
        path = IDEAS / folder / name
        data = path.read_bytes()
        pins[f'{folder}/{name}'] = hashlib.sha256(data).hexdigest()
        return data.decode('utf-8-sig')

    def table(folder, name):
        return list(csv.DictReader(io.StringIO(source(folder, name))))

    source_scope = HERE / 'Scope.md'
    pins['local_scope'] = hashlib.sha256(source_scope.read_bytes()).hexdigest()
    durations = table('round61', 'Durations.csv')
    lookup = {(int(r['hours']), identity(r)): r for r in durations}
    require(len(lookup) == len(durations) == 24, 'durations')
    rows = []
    for hours, folder in BOOKS.items():
        require('Do not replay removed trades or require this supplemental measure for eligibility.'
                in source(folder, 'Plan.md'), folder)
        groups = []
        for name in ('Sales.csv', 'Monthly.csv', 'Accounts.csv'):
            grouped = defaultdict(list)
            for r in table(folder, name):
                grouped[identity(r)].append(r)
            require(set(grouped) == set(CASES), (hours, name))
            groups.append(grouped)
        sales, months, accounts = groups
        for key in CASES:
            account, = accounts[key]
            rows.append(examine(hours, key, sales[key], months[key], account, lookup[hours, key]))
    totals = {window: summary([r for r in rows if r['window'] == window]) for window in ('full', 'restart')}
    by_hold = {f'{window}_{h}h': summary([r for r in rows if r['window'] == window and r['hours'] == h])
               for window in totals for h in BOOKS}
    require(totals['full']['common_negative_months'] == ['2026-01'] and
            totals['full']['credited_less_original_peak_at_or_below_start'] == 0 and
            totals['restart']['credited_less_original_peak_at_or_below_start'] == 12 and
            totals['restart']['original_peak_counts'] == {'2026-08': 12}, 'month disproof')
    return dict(study='PIP-442', binding=False,
                question='Does crediting all explicit charges remove every loss month and every deficit after excluding the original winning month?',
                disproof='All long accounts still lost in January 2026. Every restart excluding August 2026 remained below $8. All long accounts cleared $8 after excluding their own peak month.',
                rule='Use closed UTC exit months. Credit both commissions and fixed charges at sale. Keep adjusted prices, units, stops and times. Omit rebates on excluded exits.',
                interpretation='Monthly losses and peak-month exclusion are descriptive only. Restart dates overlap. Counts describe account rows, never independent observations or trade authority.',
                sources_relative_to='progress50/ideas', sha256=pins,
                calendar_fields=['utc_exit_month','sales','stops','debit_carried_in_usd','original_net_usd','explicit_rebate_usd','credited_net_usd'],
                totals=totals, by_hold=by_hold, accounts=rows)


def serialized():
    return json.dumps(build(), indent=2, default=str, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Result.json').read_text(encoding='utf-8'), 'Result.json')
    print('PIP-442 UTC month attribution verified.')
