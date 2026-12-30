"""PIP-130. Local exact-rational reconstruction. Run with Python 3.12 -B."""
from collections import defaultdict
from datetime import UTC, datetime
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import json
import sys

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
HERE = Path(__file__).resolve().parent
OLD = HERE.parent.parent / 'monthly_test'
PREVIOUS = ['Freeze.json', 'Calculation.json', 'TimingLock.json']
ORIGINAL = ['TimingLedger.csv', 'TimingResult.json']
YEARS = range(2016, 2026)
BILL = 4000
POLICIES = {'two': (2, 1), 'previous': (1, 1), 'current': (1, 0)}
RATES = {'standard': Q(1, 2000), 'high': Q(1, 500)}

def getrows(name):
    with (OLD / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def read(path):
    return json.loads(path.read_bytes())

def save(name, value):
    path = HERE / name
    body = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()
    if path.exists():
        assert path.read_bytes() == body, f'Changed {name}'
    else:
        with path.open('xb') as f:
            f.write(body)

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def check_locks(create=False):
    pinned = {p: digest(HERE / p) for p in ['Plan.md', '../Plan.md', 'review.py']}
    for name in PREVIOUS + ORIGINAL:
        pinned['../../monthly_test/' + name] = digest(OLD / name)
    if create:
        assert not (HERE / 'Lock.json').exists()
    else:
        assert read(HERE / 'Lock.json')['sha256'] == pinned, 'Changed review, plan or original receipt'
    for lock in PREVIOUS:
        for file, seq in read(OLD / lock)['files'].items():
            assert digest(OLD / file) == seq, 'Changed upstream file ' + file
    if create:
        save('Lock.json', {'UTC': datetime.now(UTC).isoformat(), 'sha256': pinned})

def prep(roster, dates, marks, pay, actions):
    assert sorted(set(dates)) == dates
    sessions = {d[:7]: d for d in dates}
    days = {y: [sessions[f'{y-1}-12']] + [sessions[f'{y}-{m:02}'] for m in range(1, 13)] for y in YEARS}
    names = defaultdict(dict)
    for r in roster:
        y, rank = int(r['year']), int(r['rank'])
        if rank in (1,2,3):
            assert r['published'] < r['start'] == days[y][0] and r['end'] == days[y][-1]
            assert rank not in names[y] and r['ticker'] not in names[y].values()
            names[y][rank] = r['ticker']
    expected = {(y,k,m) for y in YEARS for k in names[y].values() for m in range(13)}
    assert len(expected) == len(marks) == 390
    assert [y for y in YEARS if 'AMD' in names[y].values()] == [2019, 2020]
    factors = {}
    for rec in marks:
        y, k, m = int(rec['year']), rec['ticker'], int(rec['month'])
        val = Q(rec['price_factor'])
        assert (y,k,m) not in factors and days[y][m] == rec['day']
        assert val > 0 and (m or val == 1)
        factors[y,k,m] = val
    assert expected == set(factors)
    def act_key(r):
        return int(r['year']), r['ticker'], r['ex_date'], r['pay_date']
    keys = {act_key(r) for r in actions if Q(r['cash_per_share'])}
    assert keys == set(map(act_key, pay)) and len(pay) == len(keys) == 62
    entitlement = defaultdict(list)
    for r in pay:
        y, k, ex, when = act_key(r)
        assert ex in dates and ex <= when and k in names[y].values()
        m = next(m for m in range(1,13) if days[y][m-1] < ex <= days[y][m])
        assert Q(r['yield_on_entry']) > 0
        entitlement[y,m].append((k, when, Q(r['yield_on_entry'])))
    settles = {}
    for y in YEARS:
        for d in days[y][1:]:
            lag = 1 + (d < '2024-05-28') + (d < '2017-09-05')
            settles[d] = dates[dates.index(d) + lag]
    return days, names, factors, entitlement, settles

def load_inputs():
    register = getrows('../december_three/Register.csv')
    dates = [r['Date'] for r in getrows('../../multi_asset/Adjusted.csv')]
    marks, pay, actions = [getrows(x) for x in ['Factors.csv', 'Yields.csv', 'cash_dates/Action.csv']]
    observed = prep(register, dates, marks, pay, actions)
    for f, p in [(marks[1:], pay), (marks[:-1] + marks[:1], pay),
                 ([dict(marks[0], day='2015-12-29')] + marks[1:], pay), (marks, pay[1:])]:
        try:
            prep(register, dates, f, p, actions)
        except AssertionError:
            continue
        raise AssertionError('A missing or invalid source record was accepted')
    return observed

def fmt(x, digits=2):
    denom = 10 ** digits
    rounded = round(Q(x) * denom)
    whole, rest = divmod(abs(rounded), denom)
    return ('-' if rounded < 0 else '') + f'{whole}.{rest:0{digits}d}'

def run(data, start, omit, cost, policy):
    days, names, factors, entitlement, settles = data
    rate = RATES[cost]
    depth, lag = POLICIES[policy]
    cash = last = Q(40000)
    pending_sales = {}
    pending_div = defaultdict(Q)
    history = {}
    trades = {}
    accumulated = Q(0)
    total_fees = Q(0)
    due_dates = {}
    expenses = 0
    partial = small = low = completed = 0
    for year in YEARS:
        if year == start:
            saved = last
        available = cash + sum(pending_sales.values())
        assert available + sum(pending_div.values()) == last
        target = depth * BILL if year >= start else 0
        reserve = min(available // BILL * BILL, target)
        slot = (available - reserve)/3
        quantity = (slot - 1) / (1 + rate)
        symbols = [k for k in names[year].values() if k != omit]
        if quantity < 25:
            quantity = Q()
        initial = quantity
        bought = len(symbols) if quantity else 0
        entry_fee = bought * (1 + rate * quantity)
        purchase_cost = bought * quantity + entry_fee
        assert purchase_cost == slot * bought and available - purchase_cost >= reserve
        remaining = Q(0)
        for mo in range(1, 13):
            d = days[year][mo]
            assert all(payday < d for payday in pending_sales)
            credit = sum(pending_sales.values())
            pending_sales.clear()
            cash += credit - (purchase_cost if mo == 1 else 0)
            assert cash >= 0
            for k, payday, entitled in entitlement[year,mo]:
                if k in symbols and quantity:
                    pending_div[payday] += quantity * entitled
            dividends = sum((pending_div.pop(payday) for payday in list(pending_div) if payday < d), Q())
            cash += dividends
            before = cash
            paid = 0
            if year >= start:
                due_dates[d] = before
                if before >= BILL:
                    cash -= BILL
                    paid = BILL
                    expenses += BILL
            n = len(symbols) if quantity else 0
            mark = ''
            sale_units = Q(0)
            if mo == 12:
                sale_units = quantity
            elif n and cash < target:
                mark = days[year][mo-lag]
                basis = [factors[year,k,mo-lag] for k in symbols]
                sale_units = (target - cash + n) / ((1-rate) * sum(basis))
                if min(sale_units, quantity - sale_units) * min(basis) < 25:
                    sale_units = quantity
            assert 0 <= sale_units <= quantity and cash >= 0
            realized = [factors[year,k,mo] for k in symbols]
            settlement = ''
            proceeds = gross = sale_fee = Q()
            sold = 0
            if sale_units:
                sold = n
                gross = sale_units * sum(realized)
                sale_fee = n + rate*gross
                proceeds = gross - sale_fee
                settlement = settles[d]
                assert proceeds > 0 and settlement > d
                pending_sales[settlement] = proceeds
                if sale_units != quantity:
                    partial += n
                    small += sum(sale_units * f < 25 for f in realized)
                    low += cash + proceeds < target
                else:
                    completed += n
                for k in symbols:
                    trades[d,k] = dict(units=sale_units, original=sale_units/initial,
                                       fraction=sale_units/quantity, held=quantity, initial=initial)
            fraction = sale_units / quantity if quantity else Q()
            quantity -= sale_units
            remaining = quantity * sum(realized)
            exit_fee = remaining * rate + (n if quantity else 0)
            claims = sum(pending_div.values(), Q())
            net = remaining - exit_fee + cash + proceeds + claims
            fee = sale_fee + (entry_fee if mo == 1 else Q())
            total_fees += fee
            gain = net - last + paid
            last = net
            if year >= start:
                accumulated += gain
            history[d] = dict(cash_before_bill=before, cash=cash, paid=paid, net=net, gain=gain,
                              fees=fee, claims=claims, receivable=proceeds, settlement=settlement,
                              dividends=dividends, gross_holding=remaining, reserved_exit_fee=exit_fee,
                              sizing_mark=mark, fraction_sold=fraction, sales=sold, sale_fee=sale_fee,
                              sale_gross=gross, sale_units=sale_units, hold_units=quantity, settled=credit,
                              buy_fee=entry_fee if mo == 1 else 0, target=target)
        assert quantity == 0
    missed = [d for d in due_dates if due_dates[d] < BILL]
    first = missed[0] if missed else None
    minimum = min(due_dates, key=due_dates.get)
    assert accumulated == net + expenses - saved
    assert len(due_dates) == (2026 - start)*12 == len(missed) + expenses // BILL
    earned = max(0, min(expenses, accumulated))
    summary = dict(owed=len(due_dates), paid=expenses, bills=expenses//BILL, misses=len(missed),
                   first=first, gap=fmt(BILL - due_dates[first]) if first else None,
                   minimum=fmt(due_dates[minimum]), low_day=minimum, saved=fmt(saved),
                   fees=fmt(total_fees), end=fmt(net), cash=fmt(cash), sale_due=fmt(proceeds),
                   claims=fmt(claims), earned=fmt(accumulated), change=fmt(net-saved),
                   from_gains=fmt(earned), from_savings=fmt(expenses-earned), unpaid=len(missed)*BILL,
                   losses=fmt(max(-accumulated, 0)), retained=fmt(max(accumulated-expenses, 0)),
                   restored=net >= saved, passed=not missed and net >= saved,
                   partial=partial, completed=completed, subminimum=small, partial_short=low)
    return summary, history, trades

def all_cases():
    check_locks()
    inputs = load_inputs()
    results = {}
    for key in product((2021, 2022), ('none','AMD'), RATES, POLICIES):
        results[key] = run(inputs, *key)
    return results

def original_checks(cases):
    counts = defaultdict(int)
    original = read(OLD / 'TimingResult.json')
    for path, saved in original.items():
        mode, cost = path.split('/')
        s = cases[2021, 'none', cost, mode][0]
        for key, previous in [('year_five','saved'),('net_earned_during_spending','earned'),
                              ('partial_sale_tickets','partial'),('partial_sale_tickets_below_25','subminimum'),
                              ('partial_sale_batches_short','partial_short')]:
            assert s[previous] == saved[key]
            counts['summary_fields'] += 1
        for key in ('paid', 'bills', 'misses', 'fees', 'end'):
            assert s[key] == saved[key]
            counts['summary_fields'] += 1
        assert saved['first_missed'] == {'day':s['first'], 'shortfall':s['gap']}
        counts['summary_fields'] += 2
    for row in getrows('TimingLedger.csv'):
        line = cases[2021, 'none', row['cost'], row['quantity_at']][1][row['day']]
        assert row['settlement'] == line['settlement']
        assert row['sizing_mark'] == (line['sizing_mark'] if not row['day'][5:7] == '12' else '')
        for key in ('cash_before_bill','paid','fraction_sold','due','net'):
            exact = line['receivable' if key == 'due' else key]
            assert row[key] == fmt(exact, 14 if key == 'fraction_sold' else 9)
        counts['timing_rows'] += 1
    for row in getrows('Months.csv'):
        if row['policy'] != 'monthly':
            continue
        line = cases[2021,row['omit'],row['cost'],'current'][1][row['day']]
        assert line['settlement'] == row['settlement'] and line['sales'] == int(row['sales'])
        for key in ('paid','cash','claims','receivable','net','gain','fees','dividends','gross_holding','reserved_exit_fee'):
            assert row[key] == fmt(line[key], 9), (key, row['day'])
        counts['original_month_rows'] += 1
    assert dict(counts) == {'summary_fields':48, 'timing_rows':480, 'original_month_rows':480}
    return dict(counts)

if __name__ == '__main__':
    if sys.argv[1:] == ['lock']:
        check_locks(True)
    else:
        assert not sys.argv[1:]
        cases = all_cases()
        save('Independent.json', {'/'.join(map(str, key)): s for key, (s,h,t) in cases.items()})
        verified = original_checks(cases)
        save('PriorChecks.json', verified)
        print(verified)
        for key, (s, _, _) in cases.items():
            if key[3] == 'two':
                print(*key, s)
