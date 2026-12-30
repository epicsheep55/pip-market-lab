"""Offline earlier-decade control. Displayed dollar amounts are conditional marks."""
from __future__ import annotations
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from dataclasses import dataclass
from collections import defaultdict
import json
import csv

from lock import ROOT, GROUPS, rows, check, read

getcontext().prec = 50
SEED = D(40000)
ANNUAL = D(48000)
GOAL = SEED + ANNUAL
CENT = D("0.01")
ONE = D(1)
ZERO = D(0)


def cent(x):
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def money(x):
    return "" if x is None else str(cent(x))


def must(condition, message):
    if not condition:
        raise ValueError(message)


def close(year):
    last = date(year, 12, 31)
    return last - timedelta(days=max(0, last.weekday() - 4))


def validate_selection(records, y):
    must([int(r['rank']) for r in records] == [1, 2, 3], 'missing or duplicate rank')
    names = {r['ticker'] for r in records}
    if names == {''}:
        must(all(not r[k] for r in records for k in ('issuer','published','url')), 'partial identity')
        return
    must(len(names) == 3 and '' not in names, 'incomplete ranking')
    must(len({(r['url'], r['published'], r['search_pass']) for r in records}) == 1, 'multiple articles')
    for r in records:
        day = date.fromisoformat(r['published'])
        must(date(y, 12, 1) <= day <= date(y, 12, 29) and day < close(y), 'article after cutoff')
        if r['as_of']:
            must(date(y, 12, 1) <= date.fromisoformat(r['as_of']) <= day, 'bad observation day')
        must(r['issuer'] and r['basis'] and r['url'].startswith('http') and r['search_pass'] in {'1','2','3'}, 'source')


@dataclass(frozen=True)
class Sale:
    capital: D
    invested: D
    cash: D
    gross_sale: D
    tickets: int
    rate: D

    @property
    def gross(self):
        return self.cash + self.gross_sale

    @property
    def factor(self):
        return self.gross / self.invested if self.invested else ONE

    @property
    def fee_in(self):
        return self.capital - self.invested if self.invested else ZERO

    @property
    def fee_out(self):
        return self.tickets + self.gross_sale * self.rate

    @property
    def net(self):
        return self.gross - self.fee_out


def position(budget, bps, record, terms, direction=0, continuous=False):
    """direction -1 and +1 stress displayed precision. Never infer a missing price."""
    method = record['method']
    rate = D(bps) / 10000
    invested = (budget - ONE) / (ONE + rate)
    if invested < 25:
        return Sale(budget, ZERO, budget, ZERO, 0, rate)
    if method == 'missing':
        return None
    delta = D(record['precision']) * direction / 2
    must(D(record['precision']) > 0 and direction in {-1, 0, 1}, 'precision')
    if method == 'merger':
        units = invested / (D(record['start']) - delta)
        shares = units * D(terms['shares_per_share'])
        cash = units * D(terms['cash_per_share'])
        if not continuous:
            cash += cent((shares - int(shares)) * D(terms['fraction_price']))
            shares = D(int(shares))
        sell = shares * (D(record['end']) + delta)
        tickets = int(bool(shares))
    else:
        must(method in {'ratio','percent'}, 'unknown price method')
        factor = (D(record['end']) + delta) / (D(record['start']) - delta) if method == 'ratio' else ONE + (D(record['percent']) + delta) / 100
        tickets = int(record.get('tickets') or 1)
        cash = invested * D(record.get('cash_factor') or 0)
        sell = invested * factor - cash
    must(cash >= ZERO and sell >= ZERO and tickets >= 0 and (tickets > 0 or not sell), 'invalid cash or shares')
    sale = Sale(budget, invested, cash, sell, tickets, rate)
    must(sale.net >= ZERO, 'sale unable to cover costs')
    return sale


def load():
    groups = defaultdict(list)
    for region, years in GROUPS.items():
        selections, outcomes = (rows(f"{region}/{t}.csv") for t in ('Selections', 'Outcomes'))
        must(len(selections) == len(outcomes) == 3 * len(years), 'slot count')
        for year in years:
            validate_selection([r for r in selections if int(r['signal_year']) == year], year)
        for s, o in zip(selections, outcomes, strict=True):
            must(all(s[k] == o[k] for k in ('signal_year', 'rank', 'ticker')), 'slot identity mismatch')
            if o['method'] == 'missing':
                must(not any(o[k] for k in ('start','end','percent','precision','cash_factor','tickets')), 'missing became priced')
            else:
                must(o['ticker'] and o['source'].startswith('http'), 'return without provenance')
                if o['method'] == 'merger':
                    must(o['ticker'] == 'S' and o['signal_year'] == '2012', 'wrong merger')
            groups[int(s['signal_year']) + 1].append(o)
    benchmark = {}
    for row in rows('Index.csv'):
        year = int(row['year'])
        must(row['start'] == str(close(year - 1)) and row['end'] == str(close(year)), 'index dates')
        must(year not in benchmark and row['source'].startswith('http'), 'index source')
        benchmark[year] = dict(row, method='percent')
    must(sorted(groups) == sorted(benchmark) == list(range(2006, 2016)), 'calendar coverage')
    return groups, benchmark, read('late/Action.json')


def quote_portfolio(records, budget, bps, terms, omit=False, direction=0):
    results = [position(budget / 3, bps, record, terms, direction) for record in records]
    priced = [i for i, item in enumerate(results) if item is not None]
    subtotal = sum((results[i].net for i in priced), ZERO)
    if len(priced) != 3:
        return results, subtotal, None, ''
    winner = min(priced, key=lambda i: (-results[i].factor, records[i]['ticker']))
    total = subtotal - results[winner].net + budget / 3 if omit else subtotal
    return results, subtotal, total, records[winner]['ticker']


HEADERS = {
    'Fresh': 'year,bps,known,proceeds,needed,three,omit,omitted,index,cash,hit,repeat',
    'Carry': 'year,bps,start_year,years,three,omit,index,cash,target,hit',
    'Slots': 'year,bps,rank,ticker,method,invested,buy_cost,forced_cash,gross_sale,sell_cost,net,net_gain,gross_factor,proportional_net',
    'Bounds': 'year,bps,three_low,three_high,omit_low,omit_high,index_low,index_high,stable_omission,strict_coverage'
}


def calculate(groups, benchmark, terms, bps):
    table = {name: [] for name in HEADERS}
    previous_hit = None
    previous_year = None
    count = 0
    three = omit = index = SEED
    for y in sorted(groups):
        names = groups[y]
        if previous_year != y - 1:
            count = 0
            previous_hit = None
        previous_year = y
        positions, known_proceeds, end, winner = quote_portfolio(names, SEED, bps, terms)
        known = sum(p is not None for p in positions)
        omitted = quote_portfolio(names, SEED, bps, terms, omit=True)[2]
        needed = max(ZERO, GOAL - known_proceeds) if known < 3 else None
        market = position(SEED, bps, benchmark[y], terms)
        hit = int(end >= GOAL) if known == 3 else ''
        repeat = int(previous_hit and hit) if previous_hit is not None and known == 3 else ''
        table['Fresh'].append([y, bps, known, money(known_proceeds), money(needed), money(end),
                               money(omitted), winner, money(market.net), money(SEED), hit, repeat])
        previous_hit = hit if known == 3 else None
        edges = []
        for sign in (-1, 1):
            _, _, annual, leader = quote_portfolio(names, SEED, bps, terms, direction=sign)
            reduced = quote_portfolio(names, SEED, bps, terms, omit=True, direction=sign)[2]
            sp = position(SEED, bps, benchmark[y], terms, sign).net
            edges.append((money(annual), money(reduced), money(sp), leader))
        stable = ''
        if winner:
            worst_winner = min(position(SEED / 3, bps, row, terms, -1).factor for row in names if row['ticker'] == winner)
            best_other = max(position(SEED / 3, bps, row, terms, 1).factor for row in names if row['ticker'] != winner)
            stable = int(worst_winner > best_other)
            if not stable:
                edges = [(e[0], '', e[2], e[3]) for e in edges]
        table['Bounds'].append([y, bps, *[e[i] for i in range(3) for e in edges], stable,
                                int(y != 2013 and known == 3)])
        for record, p in zip(names, positions, strict=True):
            result = [y, bps, record['rank'], record['ticker'], record['method']]
            if p is None:
                result.extend([''] * 9)
            else:
                proportional = position(SEED / 3, bps, record, terms, continuous=True).net
                result.extend([money(p.invested), money(p.fee_in), money(p.cash), money(p.gross_sale),
                               money(p.fee_out), money(p.net), money(p.net - p.capital),
                               f'{p.factor:.12f}', money(proportional)])
            table['Slots'].append(result)
        if known != 3:
            count = 0
            continue
        if not count:
            three = omit = index = SEED
        count += 1
        three = quote_portfolio(names, three, bps, terms)[2]
        omit = quote_portfolio(names, omit, bps, terms, omit=True)[2]
        index = position(index, bps, benchmark[y], terms).net
        target = SEED + ANNUAL * count
        table['Carry'].append([y, bps, y + 1 - count, count, money(three), money(omit),
                               money(index), money(SEED), money(target), int(three >= target)])
    return table


def summary(table, bps):
    all_rows = table['Fresh']
    cohort = [r for r in all_rows if r[2] == 3]
    worst = min(cohort, key=lambda r: D(r[5]), default=None)
    return {
        'bps': bps,
        'complete_years': [r[0] for r in cohort],
        'missing_years': [r[0] for r in all_rows if r[2] != 3],
        'adjoining_pairs': sum(r[11] != '' for r in cohort),
        'fresh_hits': sum(r[10] for r in cohort),
        'repeats': sum((r[11] or 0) for r in cohort),
        'losses': sum(D(r[5]) < SEED for r in cohort),
        'above_index': sum(D(r[5]) > D(r[8]) for r in cohort),
        'worst_year': worst[0] if worst else None,
        'worst_mark': worst[5] if worst else None,
        'annual_index_hits': sum(D(r[8]) >= GOAL for r in all_rows),
        'strict_complete_years': sum(r[-1] for r in table['Bounds']),
        'segments': sum(r[3] == 1 for r in table['Carry']),
        'longest_segment': max((r[3] for r in table['Carry']), default=0),
        'small_balance': money(position(D(8), bps, {'method':'missing'}, {}).net),
    }


def render():
    stamps = [check(name) for name in ('Freeze.json','Membership.json','ActionLock.json','ScoreLock.json')]
    must(stamps == sorted(stamps), 'freeze order')
    groups, benchmark, terms = load()
    results = {bps: calculate(groups, benchmark, terms, bps) for bps in (5, 20)}
    stats = {'signals': len(groups), 'slots': 3 * len(groups),
             'named': sum(bool(r['ticker']) for group in groups.values() for r in group),
             'priced': sum(r['method'] != 'missing' for group in groups.values() for r in group),
             'model': [summary(t, bps) for bps, t in results.items()]}
    for name, header in HEADERS.items():
        data = sorted([r for t in results.values() for r in t[name]], key=lambda r: (r[0], r[1], r[2]))
        must(all(len(r) == len(header.split(',')) for r in data), f'columns in {name}')
        with (ROOT / (name + '.csv')).open('w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f, lineterminator='\n')
            writer.writerow(header.split(','))
            writer.writerows(data)
    (ROOT / 'Summary.json').write_text(json.dumps(stats, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(stats, indent=2))


if __name__ == '__main__':
    render()
