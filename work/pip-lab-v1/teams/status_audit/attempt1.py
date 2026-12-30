"""Read-only independent check of a hash-pinned Pip Status page. Python 3.12."""
import argparse
import base64
import csv
import hashlib
import io
import json
import re
import sys
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from itertools import combinations
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
STUDY = LAB / 'teams' / 'december_three'
CONTROL = LAB / 'article_control'
YEARS = range(2016, 2026)
OPEN = D(40000)
getcontext().prec = 48


def require(value, label):
    if not value:
        raise ValueError(label)


def checked(path, digest):
    content = path.read_bytes()
    require(hashlib.sha256(content).hexdigest() == digest, f'Hash disagreement at {path.name}')
    return content.decode('utf-8-sig')


def rows(path, digest):
    return list(csv.DictReader(io.StringIO(checked(path, digest))))


def cents(n):
    return int((D(n) * 100).to_integral_value(rounding=ROUND_HALF_UP))


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'Duplicate JSON field')
    return obj


def compare(actual, expected, key='page'):
    require(type(actual) is type(expected), f'{key} field type')
    if isinstance(expected, dict):
        require(actual.keys() == expected.keys(), f'{key} field names')
        return sum(compare(actual[k], v, f'{key}.{k}') for k, v in expected.items())
    if isinstance(expected, list):
        require(len(actual) == len(expected), f'{key} length')
        return sum(compare(a, v, f'{key}[{i}]') for i, (a, v) in enumerate(zip(actual, expected)))
    require(actual == expected, f'{key} expected {expected}, found {actual}')
    return 1


def evidence():
    primary = json.loads(checked(STUDY / 'Receipt.json', '023d69b095f39004adc50dea348a8aba5d795b39a4b0ff57205c41a92ef7d219'))
    first = json.loads(checked(STUDY / 'independent/Match.json', '7777b0a666ad19814d906b3b0597053e8495ff1f2fc3d1b2868325a89f3a1867'))
    second = json.loads(checked(STUDY / 'independent/Additional.json', 'e1e120be98f148432ddaa9ed3de2110b1bc85a0f2939bbc1656170219bd43721'))
    ranks = json.loads(checked(CONTROL / 'Agreement.json', '76660bd8a388ef8ebedb00d35f789d0743bf4945f5ab751df24227a4a8d13e65'))['checked']
    alternate = json.loads(checked(CONTROL / 'independent/Receipt.json', ranks['independent/Receipt.json']))
    results = json.loads(checked(CONTROL / 'Results.json', ranks['Results.json']))
    require(not results['promotion'] and not results['upper_half_all'], 'Rank decision')
    raw = {name: rows(LAB / 'teams' / name, digest) for name, digest in first['table_sha256'].items()}
    tables = {}
    for name, count in primary['rows'].items():
        key = f'december_three/{name}.csv'
        digest = primary['sha256'][f'{name}.csv']
        require(digest == first['table_sha256'].get(key, second['additional_file_sha256'].get(name)), name)
        tables[name] = raw[key] if key in raw else rows(STUDY / f'{name}.csv', digest)
        require(len(tables[name]) == count, name)
    require(sum(map(len, tables.values())) == second['total_rows'] == 2402, 'Table coverage')
    index = {int(r['year']): r for r in raw['published_leaders/Index.csv']}
    selections, outcomes = {}, {}
    for filename, records in raw.items():
        if filename.endswith(('Selections.csv', 'Outcomes.csv')):
            for r in records:
                if r['ticker']:
                    dest = selections if filename.endswith('Selections.csv') else outcomes
                    key = int(r['signal_year']) + 1, int(r['rank'])
                    require(key not in dest, 'Duplicate rank')
                    dest[key] = r
    book = {year: [] for year in YEARS}
    for record in tables['Register']:
        year, rank = int(record['year']), int(record['rank'])
        row = outcomes[year, rank]
        ref = index[year]
        require(record['ticker'] == row['ticker'] and record['outcome'] == row['source'], 'Stock source')
        require(record['start'] == ref['start'] and record['end'] == ref['end'], 'Valuation dates')
        require(first['publication'][str(year)] == record['published'] < record['start'] < record['end'], 'Chronology')
        if (year, rank) in selections:
            pick = selections[year, rank]
            require((pick['ticker'], pick['published'], pick['url']) ==
                    (record['ticker'], record['published'], record['article']), 'Printed rank')
        else:
            require(year in (2016, 2023) and rank <= 3, 'Unknown rank')
        factor = 1 + D(row['percent']) / 100 if row['method'] == 'annual' else D(row['end']) / D(row['start'])
        require(abs((factor - 1) * 100 - D(record['pct'])) <= D('5e-10'), 'Return factor')
        require(rank == len(book[year]) + 1, 'Rank order')
        book[year].append((row['ticker'], factor))
    require(len(selections) == 40 and len(outcomes) == 46 and
            [len(x) for x in book.values()] == [3, 5, 5, 5, 5, 5, 5, 3, 5, 5], 'Roster')
    return tables, book, index, results['controls'], alternate['results'], first['results'], second['monthly_cents_confirmed']


def check_cost(cost, rate, tables, book, index, controls, alternate, reference, limits):
    def table(name, **filters):
        return [r for r in tables[name] if r['cost'] == cost and r.get('rule', 'three') == 'three'
                and all(r[k] == str(v) for k, v in filters.items())]

    def one(name, **filters):
        record, = table(name, **filters)
        return record

    def annual(year, initial, ranks=(0, 1, 2), omit=None):
        gross, fee, positions = D(0), D(0), []
        names = book[year]
        for idx in (range(3) if len(names) == 3 else ranks):
            ticker, ret = names[idx]
            budget = initial / 3
            trade = (budget - 1) / (1 + rate)
            if ticker == omit or trade < 25:
                gross += budget
                continue
            proceeds = trade * ret * (1 - rate) - 1
            fee += 2 + rate * trade * (1 + ret)
            gross += proceeds
            positions.append([ticker, cents(proceeds - budget)])
        return gross, fee, positions

    years, total_fees, fresh = [], D(0), []
    capital = OPEN
    benchmark = (OPEN - 1) / (1 + rate)
    for y in YEARS:
        after, fees, stocks = annual(y, capital)
        fresh.append(annual(y, OPEN)[0])
        ledger = one('Annual', mode='carry', year=y)
        require(cents(ledger['end']) == cents(after) and cents(ledger['fees']) == cents(fees), 'Annual ledger')
        require(cents(one('Annual', mode='fresh', year=y)['end']) == cents(fresh[-1]), 'Fresh ledger')
        require(stocks == [[t['ticker'], cents(t['gain'])] for t in table('Positions', mode='carry', year=y)], 'Positions')
        benchmark *= 1 + D(index[y]['percent']) / 100
        sale = cents(benchmark * (1 - rate) - 1)
        require(sale == cents(one('Hold', year=y)['end']), 'Held index')
        gap = {2018: 'FSLR', 2024: 'article'}.get(y, '')
        cut = one('Withhold', year=y)
        require(cut['disputed'] == gap and bool(cut['end']) != bool(gap), 'Original stricter omissions')
        eight = one('Eight', year=y)
        require(D(eight['end']) == annual(y, D(8))[0] == 8 and eight['roundtrips'] == '0', 'Small case')
        years.append(dict(year=y, start=cents(capital), balance=cents(after), change=cents(after - capital),
                          stocks=stocks, issue=gap, index=sale))
        capital = after
        total_fees += fees
        if y == 2020:
            savings = after
    require(max(fresh) < 88000 and [t['year'] for t in years if t['change'] >= 4800000] == [2020, 2024, 2025], 'Hits')
    omissions = {}
    for ticker in ('AMD', 'NVDA'):
        value = OPEN
        for y in YEARS:
            value = annual(y, value, omit=ticker)[0]
        omissions[ticker] = cents(value)
        require(cents(one('EachIssuer', omitted=ticker)['end']) == cents(value) < 52000000, 'Issuer exclusion')
    scenarios = {}
    for policy, floor in (('available', 0), ('surplus', 40000)):
        value, summary, missed = savings, [], []
        for y in range(2021, 2026):
            count = min(12, max(0, int((value - floor) // 4000)))
            reserve = count * 4000
            value -= reserve
            after, fees, _ = annual(y, value)
            entry = one('Bills', year=y, policy=policy)
            require([cents(entry[k]) for k in ('investable', 'fees', 'end')] ==
                    [cents(v) for v in (value, fees, after)], 'Reserve and investment')
            summary.append(dict(year=y, num=count, paid=reserve * 100, balance=cents(after),
                                growth=cents(after - value), left=cents(value)))
            for m in range(1, 13):
                date = f'{y}-{m:02d}'
                row = one('Months', month=date, policy=policy)
                paid = min(4000, reserve)
                reserve -= paid
                require([D(row[k]) for k in ('due', 'paid', 'remaining_reserve')] == [4000, paid, reserve], 'Payment')
                if not paid:
                    missed.append(date)
            value = after
        paid = (60 - len(missed)) * 4000
        scenarios[policy] = dict(months=paid // 4000, first=missed[0], years=summary, paid=paid * 100,
                                 end=cents(value), growth=cents(value + paid - savings), used=cents(savings - value))
    limit = limits['three/' + cost]
    boundary = reference['three/' + cost]['restoration_ceiling']
    for amount, k in [(limit, 'end'), (limit + 1, 'end_plus_one_cent')]:
        value = savings
        for y in range(2021, 2026):
            value, _, stocks = annual(y, value - D(amount) * 12 / 100)
            require(len(stocks) == 3, 'Restoration trade sizes')
        require((value >= savings) == (amount == limit) and cents(value) == cents(boundary[k]), 'Restoration boundary')
    panels = []
    for original, (start, finish) in zip(controls[cost], [(2016, 2020), (2021, 2025), (2016, 2025)], strict=True):
        ref = alternate[f'{cost} {start}-{finish}']
        fixed = []
        for triple in combinations(range(5), 3):
            value = OPEN
            for y in range(start, finish + 1):
                value = annual(y, value, ranks=triple)[0]
            selector = ''.join(str(i + 1) for i in triple)
            require(cents(value) == cents(ref['fixed']['usd_by_ranks'][selector]), 'Fixed rank')
            fixed.append(value)
        place = 1 + sum(x > fixed[0] for x in fixed)
        goal = 40000 + 48000 * (finish + 1 - start)
        n = 10 ** sum(len(book[y]) == 5 for y in range(start, finish + 1))
        require(original['positions'] == ref['combinations'] == n and sum(ref['vs_top'].values()) == n, 'Combination count')
        require(original['others']['below'] == ref['vs_top']['below'] and ref['vs_top']['equal'] == 1, 'Other paths')
        require(original['median'] == ref['quartile_pairs']['50']['midpoint'], 'Variable rank median')
        require(original['fixed_place'] == place and cents(original['fixed_middle']) == cents(median(fixed)), 'Fixed median')
        require(original['target'] == goal and (fixed[0] >= goal) == (n == 100000000), 'Target')
        panels.append(dict(span=f'{start}–{finish % 100}', top=cents(fixed[0]), middle=cents(median(fixed)),
                           median=cents(original['median']), place=place, below=ref['vs_top']['below'], n=n, goal=goal * 100))
    return dict(years=years, end=cents(capital), average=cents((capital - OPEN) / 120), fees=cents(total_fees),
                best=cents(max(fresh)), omit=omissions, bills=scenarios, limit=limit, panels=panels)


def run():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('page', type=Path)
    args.add_argument('sha256', help='Full SHA-256 supplied separately for this page')
    opt = args.parse_args()
    require(sys.version_info[:2] == (3, 12), 'Use Python 3.12')
    html = checked(opt.page, opt.sha256)
    script, = re.findall(r'<script>(.*?)</script>', html, re.S)
    digest = base64.b64encode(hashlib.sha256(script.replace('\r\n', '\n').encode()).digest()).decode()
    require("script-src 'sha256-" + digest + "'" in html, 'Embedded script approval')
    data, = re.findall(r'^const dataset=(.+);$', script, re.M)
    actual = json.loads(data, object_pairs_hook=unique)
    refs = evidence()
    expected = {cost: check_cost(cost, rate, *refs) for cost, rate in [('standard', D('.0005')), ('higher', D('.002'))]}
    count = compare(actual, expected)
    print(json.dumps(dict(page=opt.page.name, sha256=opt.sha256, fields=count, source_returns=46,
                         annual_accounts=20, reserve_months=240, fixed_results=60, changing_panels=6,
                         reconciliation_wording=('came from gains' not in script and 'came from savings' not in script),
                         named_2022_caution=('Marathon Oil' in html and '2022' in html),
                         checker=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()), indent=2))


if __name__ == '__main__':
    run()
