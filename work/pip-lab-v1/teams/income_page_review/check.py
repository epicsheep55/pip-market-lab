"""Read-only audit of IncomeCheck using Python 3.12 -B -I -S."""
import argparse
import base64
import csv
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from itertools import product
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / 'bill_buffer_followup'
REVIEW = '0703f68fff799c721281e3c63d74b8b0eb1aa99d0fc28b8d88b9a0b5ae99a5fc'
ORIGINAL = '59626fa1552365c9a11f5f0aa78608e26c73cd48a545eed480053bbe10625a8f'
getcontext().prec = 60


def need(ok, label):
    if not ok:
        raise ValueError(label)


def close(a, b, label):
    need(abs(D(a) - D(b)) < D('1e-9'), f'{label} difference {D(a)-D(b)}')


def cents(v):
    return int((D(v)*100).to_integral_value(rounding=ROUND_HALF_UP))


def sealed(path, digest):
    raw = path.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == digest, 'Hash disagreement at ' + path.name)
    return raw.decode('utf-8-sig')


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), 'Duplicate key')
    return obj


def same(a, b, location='page'):
    need(type(a) is type(b), location + ' type')
    if isinstance(b, dict):
        need(a.keys() == b.keys(), location + ' fields')
        return sum(same(a[k], v, f'{location}.{k}') for k, v in b.items())
    if isinstance(b, list):
        need(len(a) == len(b), location + ' length')
        return sum(same(x, y, f'{location}[{n}]') for n, (x, y) in enumerate(zip(a, b)))
    need(a == b, f'{location} expected {b} received {a}')
    return 1


def source():
    folder = SRC / 'independent'
    pins = json.loads(sealed(folder / 'Receipt.json', REVIEW))['files']
    ref = {name: sealed(folder/name, sha) for name, sha in pins.items()}
    matched = json.loads(ref['Match.json'])
    independent = json.loads(ref['Independent.json'])
    files = {name: sealed(SRC/name, sha) for name, sha in matched['files'].items()}
    for name, digest in json.loads(files['Receipt.json'])['files'].items():
        need(digest == matched['files'][name], name)
    inputs = json.loads(files['Inputs.json'])['files']
    for name in ('Plan.md', '../monthly_test/Factors.csv', '../monthly_test/Yields.csv',
                 '../december_three/Register.csv', '../../multi_asset/Adjusted.csv'):
        files[name] = sealed(SRC/name, inputs[name])

    def table(name):
        return list(csv.DictReader(io.StringIO(files[name])))

    months, orders = defaultdict(list), defaultdict(list)
    for r in table('Months.csv'):
        months[r['case']].append(r)
    for r in table('Reductions.csv'):
        orders[r['case'], r['day']].append(r)
    allocation = unique([((r['case'], int(r['year'])), r) for r in table('Allocations.csv')])
    cases = unique([(r['case']+'/'+r['end_year'], r) for r in table('Cases.csv')])
    verified = matched['verified']
    need(len(cases) == verified['endpoints'] == 32 and len(allocation) == verified['allocations'] == 240, 'Endpoints')
    need(sum(map(len, months.values())) == verified['months'] == 2880, 'Monthly count')
    need(sum(map(len, orders.values())) == verified['reductions'] == 2730, 'Order count')
    days = [r['Date'] for r in table('../../multi_asset/Adjusted.csv')]
    releases = {d: days[i+1+(d < '2024-05-28')+(d < '2017-09-05')]
                for i, d in enumerate(days) if '2016' <= d[:4] <= '2025'}
    prices, dates, picks, events = {}, {}, defaultdict(list), defaultdict(list)
    for r in table('../monthly_test/Factors.csv'):
        y, m = int(r['year']), int(r['month'])
        prices[y, m, r['ticker']] = D(r['price_factor'])
        need(dates.setdefault((y, m), r['day']) == r['day'], 'Issuer date')
    for r in table('../december_three/Register.csv'):
        if int(r['rank']) <= 3:
            picks[int(r['year'])].append(r['ticker'])
    for r in table('../monthly_test/Yields.csv'):
        events[int(r['year']), int(r['ex_date'][5:7])].append(r)
    need(len(prices) == 390 and sum(map(len, events.values())) == 62, 'Factor coverage')
    return months, orders, allocation, cases, independent, prices, dates, picks, events, releases


def expected():
    months, orders, allocation, cases, independent, price, dates, picks, events, releases = source()
    series, summaries = {}, {}
    for first, omitted, cost, timing in product([2021, 2022], ['none','AMD'], ['standard','high'], ['DD','JJ','JD','DJ']):
        if first == 2021 and timing[0] != timing[1]:
            continue
        key = f'{first}/{omitted}/{cost}/{timing}'
        rate = D('.0005') if cost == 'standard' else D('.002')
        history = months.pop(key)
        need(len(history) == 120, key)
        series[key] = []
        net = cash = D(40000)
        due = fees = D(0)
        dividends = defaultdict(D)
        window = []
        for i, row in enumerate(history):
            year, m = 2016+i//12, 1+i%12
            day = dates[year, m]
            need(row['day'] == day and day[:7] == f'{year}-{m:02}', 'Month order')
            spend = year >= first
            need(int(row['spending']) == spend, 'Payment phase')
            convention = timing[int(year >= 2022)]
            jan = int(convention == 'J')
            if i == (first-2016)*12:
                opening = net
            cash += due
            entry = D(0)
            if m == 1:
                ticket = allocation.pop((key, year))
                reset = dates[year, 0]
                decision = releases[reset] if jan and year > 2016 else reset
                need((ticket['convention'], ticket['allocation'], ticket['execution']) ==
                     (convention, decision, dates[year, jan]), 'Purchase dates')
                budget = cash + sum(v for d, v in dividends.items() if d < decision)
                reserve = min(2+jan, int(budget//4000))*4000 if spend else 0
                close(ticket['budget'], budget, 'Investment budget')
                close(ticket['reserved'], reserve, 'Annual reserve')
                size = ((budget - reserve)/3-1)/(1+rate)
                shares = {s: size/price[year, jan, s] for s in picks[year] if s != omitted and size >= 25}
                need(len(shares) == int(ticket['bought']), 'Purchase count')
                entry = len(shares)*(1 + rate*size)
                close(ticket['entry_fees'], entry, 'Entry costs')
                cash -= len(shares)*size + entry
            if m > jan:
                for ev in events[year, m]:
                    dividends[ev['pay_date']] += shares.get(ev['ticker'], D(0))*D(ev['yield_on_entry'])
            incoming = sum(dividends.pop(dt) for dt in sorted(dividends) if dt < day)
            close(incoming, row['dividends'], 'Cash dividends')
            cash += incoming
            if abs(cash - 4000) < D('1e-30'):
                cash = D(4000)
            before = cash
            paid = 4000 if spend and cash >= 4000 else 0
            cash -= paid
            due, charges = D(0), D(0)
            tickets = orders.pop((key, day), [])
            if tickets:
                need(set(shares) == {t['ticker'] for t in tickets} and len(tickets) == len(shares), 'Sale roster')
                need(m > jan and (spend or m == 12), 'Sale timing')
            for t in tickets:
                ticker = t['ticker']
                need(t['settlement'] == releases[day] and day < t['settlement'], 'Settlement date')
                need(t['sizing_mark'] == (dates[year, m-1] if m < 12 else ''), 'Lagged sizing')
                close(shares[ticker], t['units_before'], 'Units held')
                quantity = D(t['units_sold'])
                value = quantity*price[year, m, ticker]
                close(value, t['gross'], 'Value sold')
                charge = 1 + rate*value
                close(charge, t['fee'], 'Exit cost')
                charges += charge
                due += value - charge
                shares[ticker] -= quantity
                close(shares[ticker], t['units_left'], 'Units left')
                if abs(shares[ticker]) < D('1e-30'):
                    del shares[ticker]
            fees += charges + entry
            settlement = releases[day] if tickets else ''
            need(row['settlement'] == settlement and (not settlement or i == 119 or settlement < history[i+1]['day']), 'Cash timing')
            claims = sum(dividends.values())
            held = sum(u*price[year, m, s] for s, u in shares.items())
            reserved = len(shares) + rate*held
            after = cash + held - reserved + claims + due
            gain = after + paid - net
            if abs(gain) < D('1e-30'):
                gain = D(0)
            for col, v in dict(cash_before_bill=before, paid=paid, cash=cash, due=due,
                               claims=claims, gross_holding=held, reserved_exit_fee=reserved, fees=charges+entry,
                               gain=gain, net=after).items():
                close(row[col], v, f'{key} {day} {col}')
            net = after
            series[key].append([day, cents(net), cents(gain), cents(before), cents(paid),
                                cents(due), cents(claims), settlement])
            if spend:
                window.append((day, net, gain, paid))
            if m == 12:
                need(not shares, 'Open year-end position')
                if year == 2025 or (first == 2021 and year == 2024):
                    name = key + '/' + str(year)
                    summaries[name] = endpoint(name, cases.pop(name), independent.pop(name), opening, window, cash, due, claims, fees)
    need(not any([months, orders, allocation, cases, independent]), 'Unused records')
    need({k for k, v in summaries.items() if v['ok']} ==
         {'2022/none/standard/DD/2025', '2022/none/high/DD/2025'}, 'Unexpected success')
    return dict(s=series, r=summaries)


def endpoint(name, lead, referee, opening, window, cash, due, claims, fees):
    unpaid = [d for d, _, _, amount in window if not amount]
    total = sum(amount for _, _, _, amount in window)
    earned = sum(g for _, _, g, _ in window)
    net = window[-1][1]
    close(earned, net + total - opening, 'Withdrawal bridge')
    expected_row = dict(start=(int(name[:4])-2016)*12, n=len(window), end=cents(net), before=cents(opening),
                        paid=cents(total), count=total//4000, growth=cents(earned), first=unpaid[0] if unpaid else '',
                        lo=cents(min(n for _, n, _, _ in window)), loss=sum(g < 0 for _, _, g, _ in window),
                        worst=cents(min(g for _, _, g, _ in window)), delta=cents(net-opening),
                        ok=not unpaid and net >= opening, liquid=cents(cash), sale=cents(due),
                        claims=cents(claims), pending=cents(claims+due), fees=cents(fees))
    for field, original, independent_field in [
        ('end','end','net'), ('before','savings','opening'), ('paid','paid','paid'),
        ('growth','net_earned_during_spending','earned'), ('lo','lowest_net','low_net'),
        ('worst','worst_gain','worst'), ('delta','savings_change','change'), ('liquid','closing_cash','cash'),
        ('sale','pending_sales','due'), ('claims','final_claims','claims'), ('fees','fees','fees')]:
        need(expected_row[field] == cents(lead[original]) == cents(referee[independent_field]), name+' '+field)
    for field, original, independent_field in [
        ('count','bills','bills'), ('n','deadline_count','count'), ('loss','losing_months','losses'),
        ('ok','all_paid_and_restored','passed'), ('first','first_missed','first')]:
        need(str(expected_row[field]) == lead[original] and expected_row[field] ==
             (referee[independent_field] if referee[independent_field] is not None else ''), name+' '+field)
    return expected_row


def verify(path, digest):
    html = sealed(path, digest)
    js, = re.findall(r'<script>(.*?)</script>', html, re.S)
    pin = base64.b64encode(hashlib.sha256(js.replace('\r\n', '\n').encode()).digest()).decode()
    need("script-src 'sha256-" + pin + "'" in html, 'Script digest')
    payload, = re.findall(r'^const dataset=(.+);$', js, re.M)
    data = json.loads(payload, object_pairs_hook=unique)
    reference = expected()
    issues = []
    if digest == ORIGINAL:
        for k, v in reference['r'].items():
            precise = v.pop('pending')
            shown = v['sale'] + v['claims']
            if precise != shown:
                issues.append(dict(scenario=k, shown_cents=shown, expected_cents=precise))
        issues.append('The skipped-bill text implies continued investment even without holdings.')
    else:
        need('usd(r.pending,2)' in js and 'usd(r.sale+r.claims,2)' not in js, 'Pending subtotal must use unrounded components')
        need('Missing a bill left more money invested' not in html and 'in cash after the bill.' not in js, 'Skipped payment wording')
    fields = same(data, reference)
    return dict(page=path.name, sha256=digest, checker=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                histories=len(data['s']), summaries=len(data['r']), months=2880, allocations=240,
                sale_tickets=2730, matched_fields=fields, presentation_issues=issues)


if __name__ == '__main__':
    need(sys.version_info[:2] == (3,12), 'Python 3.12 required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('page', type=Path)
    parser.add_argument('sha256')
    args = parser.parse_args()
    result = verify(args.page, args.sha256)
    print(json.dumps(result, indent=2))
    sys.exit(bool(result['presentation_issues']))
