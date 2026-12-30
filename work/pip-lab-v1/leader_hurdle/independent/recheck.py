"""Offline, independent ticket-level replay. No imports from either other study."""
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / 'teams' / 'published_leaders'
SEED = F(40_000)
GOAL = SEED + 120 * 4_000
GRID = 10**14  # ticks per percentage point
YEARS = tuple(range(2016, 2026))
MISSING = (2016, 2023)
SEGMENTS = (range(2017, 2023), range(2024, 2026))
COSTS = {'standard': F(5, 10000), 'higher': F(20, 10000)}
checks = Counter()


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def load(file):
    return json.loads(file.read_text(encoding='utf-8-sig'))


def pins():
    locked = load(HERE / 'Lock.json')
    for key, path in [('protocol', HERE / 'Protocol.md'), ('plan', HERE.parent / 'Plan.md'),
                      ('receipt', SRC / 'Receipt.json'), ('score', SRC / 'ScoreLock.json')]:
        check(locked[key] == sha(path), ('changed', path.name))
    receipt = load(SRC / 'Receipt.json')
    score = load(SRC / 'ScoreLock.json')
    for label in ('input_sha256', 'output_sha256'):
        for key, digest in receipt[label].items():
            if key.startswith('../'):
                # External cross-checks are outside the source boundary.
                checks['out_of_scope_reference_hashes_skipped'] += 1
                continue
            path = (SRC / key).resolve()
            check(path.is_relative_to(SRC) and sha(path) == digest, key)
            checks[label] += 1
    for key, digest in score['sha256'].items():
        check(receipt['input_sha256'][key] == digest, key)
        checks['score_lock_hashes'] += 1
    freeze = load(SRC / 'Freeze.json')
    check(sha(SRC / 'Plan.md') == freeze['plan'].lower(), 'source plan')
    for block in ['early', 'middle', 'recent']:
        lock = load(SRC / block / 'SelectionLock.json')
        check(sha(SRC / block / 'Selections.csv') == lock['sha256'].lower(), block)
        check(datetime.fromisoformat(freeze['utc']) < datetime.fromisoformat(lock['utc'])
              < datetime.fromisoformat(score['utc']) < datetime.fromisoformat(locked['utc']), block)
        checks['selection_locks'] += 1


def rows(name, fields):
    with (SRC / name).open(encoding='utf-8-sig', newline='') as stream:
        out = {}
        for row in csv.DictReader(stream):
            key = tuple(row[f] for f in fields.split())
            check(key not in out, ('duplicate', name, key))
            out[key] = row
        return out


def fmt(number, places=6):
    # Precision applies to output only. Use exact rounding to nearest, ties to even.
    n = round(number * 10**places)
    return ('-' if n < 0 else '') + str(abs(n) // 10**places) + '.' + str(abs(n) % 10**places).zfill(places)


def compare(row, **values):
    for key, value in values.items():
        check(abs(F(row[key]) - value) <= F(1, 2_000_000), (row.get('year'), key, row[key], fmt(value, 10)))
        checks['six_decimal_matches'] += 1


def load_inputs():
    register = rows('Register.csv', 'year rank')
    dates = rows('Index.csv', 'year')
    books = {n: {} for n in (-1, 0, 1)}
    remaining = set(register)
    for block in ('early', 'middle', 'recent'):
        selections = rows(block + '/Selections.csv', 'signal_year rank')
        outcomes = rows(block + '/Outcomes.csv', 'signal_year rank')
        check(selections.keys() == outcomes.keys(), block)
        for key, source in outcomes.items():
            y, rank = int(key[0]) + 1, key[1]
            pair = str(y), rank
            remaining.remove(pair)
            s, row = selections[key], register[pair]
            ticker, method = source['ticker'], source['method']
            calendar = dates[(str(y),)]
            check(row['entry'] == calendar['start'] and row['exit'] == calendar['end'], pair)
            check(row['block'] == block and row['signal_year'] == key[0] and
                  row['published'] == s['published'] and row['article'] == s['url'] and
                  ticker == s['ticker'] == row['ticker'] and row['method'] == method and
                  row['outcome'] == source['source'], pair)
            if y in MISSING:
                check(method == 'missing' and not any([ticker, row['article'], row['published'],
                      row['pct'], row['low_pct'], row['high_pct'], row['outcome'],
                      source['start'], source['end'], source['percent']]), pair)
                checks['missing_slots'] += 1
                continue
            pub = date.fromisoformat(s['published'])
            check(date(y-1, 12, 1) <= pub <= date(y-1, 12, 29)
                  and pub < date.fromisoformat(row['entry']) < date.fromisoformat(row['exit']), pair)
            check(ticker and source['source'] and method in ('ratio', 'annual', 'graph'), pair)
            checks['priced_slots'] += 1
            for n, book in books.items():
                half_unit = F(source['precision']) * n / 2
                if method == 'annual':
                    multiple = 1 + (F(source['percent']) + half_unit) / 100
                else:
                    multiple = (F(source['end']) + half_unit) / (F(source['start']) - half_unit)
                check(multiple > 0, pair)
                field = {-1: 'low_pct', 0: 'pct', 1: 'high_pct'}[n]
                compare(row, **{field: 100 * (multiple - 1)})
                book.setdefault(y, {})[int(rank)] = (ticker, multiple)
    check(not remaining and len(register) == 50 and checks['missing_slots'] == 10, 'slots')
    for book in books.values():
        check(set(book) == set(YEARS) - set(MISSING), 'calendar')
        for y, picks in book.items():
            check(set(picks) == set(range(1, 6)) and len({v[0] for v in picks.values()}) == 5, y)
    for year, picks in books[0].items():
        top = winner(picks)
        check(books[-1][year][top][1] > max(v[1] for i, v in books[1][year].items() if i != top), year)
        checks['winner_robust_to_rounding'] += 1
    return books


def winner(picks):
    return min(picks, key=lambda i: (-picks[i][1], picks[i][0]))


def tickets(opening, picks, cost, omit):
    check(len(picks) == 5, 'missing price')
    reserve = opening / 5
    skipped = winner(picks) if omit else None
    invested = (reserve - 1) / (1 + cost)
    check(invested >= 25, 'opening minimum')
    entry = 1 + cost * invested
    result = {}
    for rank, (_, multiple) in picks.items():
        if rank == skipped:
            continue
        gross = invested * multiple
        exit_fee = 1 + gross * cost
        net = gross - exit_fee
        result[rank] = dict(reserved=reserve, invested=invested, entry_fee=entry,
                            gross=gross, exit_fee=exit_fee, net=net, gain=net-reserve)
    cash = reserve if omit else F(0)
    closing = cash + sum(t['net'] for t in result.values())
    return closing, invested, result


def measure(book):
    fresh = rows('Fresh.csv', 'cost year')
    carry = rows('Carry.csv', 'cost year')
    pos = rows('Positions.csv', 'cost year rank')
    check(len(fresh) == len(carry) == 20 and len(pos) == 100, 'table sizes')
    ledgers, bests = [], {}
    for label, cost in COSTS.items():
        for y in MISSING:
            for table in (fresh, carry):
                row = table[label, str(y)]
                check(row['priced'] == '0' and not any(row[f] for f in
                      ['basket','without_best','fees','open','annual_gain','omitted','span_begin']), 'gap')
            for rank in range(1, 6):
                p = pos[label, str(y), str(rank)]
                check(not any(p[f] for f in ['ticker','invested','entry_fee','gross','exit_fee','net','gain']), 'empty')
                compare(p, reserved=SEED/5)
                checks['empty_position_rows'] += 1
        for portfolio in ('basket', 'without_best'):
            omit = portfolio == 'without_best'
            starts = {}
            for period in SEGMENTS:
                balance = SEED
                for year in period:
                    key = label, str(year)
                    picks = book[year]
                    best = picks[winner(picks)][0]
                    for table, opening, style in ((fresh, SEED, 'fresh'), (carry, balance, 'carry')):
                        row = table[key]
                        ending, minimum, trades = tickets(opening, picks, cost, omit)
                        gross = sum(t['gross'] for t in trades.values())
                        entry = sum(t['entry_fee'] for t in trades.values())
                        exit_fee = sum(t['exit_fee'] for t in trades.values())
                        idle = opening/5 if omit else F(0)
                        check(sum(t['invested'] for t in trades.values()) + entry + idle == opening, 'budget')
                        check(ending == idle + gross - exit_fee, 'proceeds')
                        check(row['omitted'] == best and row['priced'] == '5', key)
                        compare(row, **{portfolio: ending})
                        span = year if style == 'fresh' else period.start
                        if not omit:
                            check(int(row['span_begin']) == span and int(row['elapsed']) == year-span+1, key)
                            compare(row, open=opening, fees=entry+exit_fee, annual_gain=ending-opening,
                                    annual_average=(ending-opening)/12, cumulative_average=(ending-SEED)/(12*(year-span+1)))
                        if style == 'fresh':
                            starts[year] = ending
                            if not omit:
                                for rank, trade in trades.items():
                                    p = pos[label, str(year), str(rank)]
                                    check(p['ticker'] == picks[rank][0], key)
                                    compare(p, **trade)
                                    checks['reconciled_positions'] += 1
                        else:
                            balance = ending
                        ledgers.append(dict(cost=label, portfolio=portfolio, style=style, start=span,
                            year=year, omitted=best if omit else '', opening_usd=fmt(opening),
                            idle_usd=fmt(idle), ticket_usd=fmt(minimum), entry_fees_usd=fmt(entry),
                            gross_sales_usd=fmt(gross), exit_fees_usd=fmt(exit_fee),
                            net_balance_usd=fmt(ending), net_gain_usd=fmt(ending-opening)))
            peak = max(starts, key=starts.get)
            bests[label, portfolio] = peak, 100 * (starts[peak]/SEED - 1)
    return ledgers, bests


def trial(book, cost, omit, solve_for, fixed, candidate):
    # Return a distance from the hypothetical goal only. No cross-gap history is recorded.
    balance = SEED
    smallest = None
    for year in YEARS:
        if year in MISSING:
            rate = candidate if solve_for in ('both', str(year)) else fixed
            balance *= (100 + F(rate)) / 100
        else:
            balance, size, _ = tickets(balance, book[year], cost, omit)
            smallest = size if smallest is None else min(smallest, size)
    return balance - GOAL, smallest


def bisect(book, cost, omit, solve_for='both', fixed=None):
    def test(tick):
        return trial(book, cost, omit, solve_for, fixed, F(tick, GRID))
    lo, hi = -90 * GRID, 100 * GRID
    check(test(lo)[0] < 0, 'lower bracket')
    while test(hi)[0] < 0:
        hi *= 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if test(mid)[0] < 0:
            lo = mid
        else:
            hi = mid
    left, _ = test(lo)
    right, minimum = test(hi)
    check(-F(1, 10**8) < left < 0 <= right < F(1, 10**8), 'bracket or residual')
    checks['bracketed_thresholds'] += 1
    return F(hi, GRID), minimum, right


def thresholds(books, bests):
    scenarios = [('both', None)] + [('2023', x) for x in range(-50, 101, 25)] + [('2016', x) for x in (-25, 0)]
    out, rounding = [], []
    for label, cost in COSTS.items():
        for portfolio in ('basket', 'without_best'):
            omit = portfolio == 'without_best'
            year, peak = bests[label, portfolio]
            for target, fixed in scenarios:
                needed, minimum, residual = bisect(books[0], cost, omit, target, fixed)
                out.append(dict(cost=label, portfolio=portfolio, solve_for=target,
                           fixed_pct='' if fixed is None else fixed, required_net_pct=fmt(needed, 14),
                           minimum_ticket_usd=fmt(minimum, 10), residual_usd=fmt(residual, 20),
                           best_fresh_year=year, best_fresh_net_pct=fmt(peak, 14)))
                if target != 'both':
                    continue
                lowest = bisect(books[1], cost, omit)[0]
                highest = bisect(books[-1], cost, omit)[0]
                check(lowest < needed < highest, 'rounding direction')
                bounds = [max(100*(tickets(SEED, picks, cost, omit)[0]/SEED-1)
                              for picks in books[s].values()) for s in (-1,1)]
                check(bounds[0] <= peak <= bounds[1], 'fresh peak rounding')
                rounding.append(dict(cost=label, portfolio=portfolio, min_common_net_pct=fmt(lowest,14),
                    max_common_net_pct=fmt(highest,14), min_best_fresh_net_pct=fmt(bounds[0],14),
                    max_best_fresh_net_pct=fmt(bounds[1],14)))
    return out, rounding


def negative_tests():
    picks = {i:(chr(70-i), F(1)) for i in range(1,6)}
    check(winner(picks) == 5, 'alphabetical tie')
    for label, fee in COSTS.items():
        budget = 5 * (25 * (1 + fee) + 1)
        close, ticket, _ = tickets(budget, picks, fee, False)
        check(ticket == 25 and budget-close == 10 + 250 * fee, label)
        for amount, names, reason in [(F(8), picks, 'opening minimum'),
                (budget - F(1,100), picks, 'opening minimum'), (SEED, {}, 'missing price')]:
            try:
                tickets(amount, names, fee, True)
            except ValueError as err:
                check(str(err) == reason, 'failure reason')
                checks['rejected_synthetic_inputs'] += 1
            else:
                raise ValueError('invalid input accepted')


def write_table(name, content):
    with (HERE/name).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=content[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(content)


def main():
    check(sys.version_info[:2] == (3,12), 'use Python 3.12')
    pins()
    negative_tests()
    books = load_inputs()
    ledgers, bests = measure(books[0])
    conditional, precision = thresholds(books, bests)
    check((len(ledgers), len(conditional), len(precision)) == (64,40,4), 'row counts')
    pins_before = checks.copy()
    checks.clear()
    pins()  # Re-read file hashes before emitting the verified calculations.
    check(all(pins_before[k] == v for k,v in checks.items()), 'source counts')
    write_table('Known.csv', ledgers)
    write_table('Thresholds.csv', conditional)
    write_table('Precision.csv', precision)
    report = dict(python=sys.version.split()[0], checks=pins_before, unobserved=list(MISSING),
                  ten_year_outcome=None, measured_rows=len(ledgers), conditional_rows=len(conditional),
                  precision_rows=len(precision), verified_sha256={name:sha(HERE/name) for name in
                  ['Lock.json','Protocol.md','recheck.py','Known.csv','Thresholds.csv','Precision.csv']})
    (HERE / 'Checks.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',
                                    encoding='utf-8',newline='\n')
    print(json.dumps(pins_before))


if __name__ == '__main__':
    main()
