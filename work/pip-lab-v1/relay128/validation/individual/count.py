"""Independent inclusive monthly tails for the fixed PIP-433 long histories."""
from bisect import bisect_left, bisect_right
import csv
from datetime import datetime, UTC
from fractions import Fraction
from itertools import product
from pathlib import Path

IDEAS = Path(__file__).resolve().parents[3] / 'progress50' / 'ideas'
STUDIES = {24: (47, 'new'), 48: (61, 'delayed'), 72: (59, 'delayed')}
MONTHS = tuple(f'{2025 + i // 12}-{i % 12 + 1:02}' for i in range(7, 23))
SCALE = 10**12


def exact(raw):
    value = Fraction(raw) * SCALE
    if value.denominator != 1:
        raise ValueError(f'Unexpected precision {raw}')
    return value.numerator


def read_full(round_id, filename):
    with (IDEAS / f'round{round_id}' / filename).open(encoding='utf-8-sig', newline='') as fh:
        for row in csv.DictReader(fh):
            if row['window'] == 'full':
                yield row


def subsets(values):
    sums = [0]
    for value in values:
        sums += [s + value for s in sums]
    return sums


def tail(values):
    # For subset F of months whose signs change, signed total = T - 2 * sum(F).
    pivot = len(values) // 2
    left = subsets(values[:pivot])
    right = sorted(subsets(values[pivot:]))
    inclusive = sum(bisect_right(right, -x) for x in left)
    strict = sum(bisect_left(right, -x) for x in left)
    return inclusive, inclusive - strict, len(left) * len(right)


def reconstruct():
    accounts = {}
    for row in read_full(61, 'Durations.csv'):
        key = int(row['hours']), row['feed'], int(row['micro'])
        assert key not in accounts
        accounts[key] = row
    assert set(accounts) == set(product(STUDIES, ['binance', 'kucoin'], [0, 200]))
    for hours, (study, prefix) in STUDIES.items():
        totals = {key: dict.fromkeys(MONTHS, 0) for key in accounts if key[0] == hours}
        counts = {key: dict.fromkeys(MONTHS, 0) for key in totals}
        last = {}
        cash = dict.fromkeys(totals, 8 * SCALE)
        for row in read_full(study, 'Sales.csv'):
            key = hours, row['feed'], int(row['micro'])
            entry, exit_at = (datetime.fromisoformat(row[name]) for name in ('entry', 'exit'))
            assert entry.tzinfo == exit_at.tzinfo == UTC and entry <= exit_at
            assert key not in last or entry >= last[key]
            last[key] = exit_at
            month = exit_at.strftime('%Y-%m')
            net = exact(row['net'])
            assert net == exact(row['credit']) - exact(row['debit'])
            totals[key][month] += net
            counts[key][month] += 1
            cash[key] += net
            assert cash[key] == exact(row['settled'])
        seen = set()
        for row in read_full(study, 'Monthly.csv'):
            key = hours, row['feed'], int(row['micro'])
            month = row['month']
            assert (key, month) not in seen
            seen.add((key, month))
            assert totals[key][month] == exact(row[prefix + '_net'])
            assert counts[key][month] == int(row[prefix + '_sales'])
        assert seen == set(product(totals, MONTHS))
        for key, amounts in totals.items():
            case = accounts[key]
            n = sum(counts[key].values())
            assert n == int(case['sales'])
            assert sum(amounts.values()) == exact(case['net'])
            assert cash[key] == exact(case['cash'])
            assert list(counts[key].values()).count(0) == int(case['empty_months'])
            count, ties, denom = tail(tuple(amounts.values()))
            assert 1 <= ties <= count <= denom == 65536
            yield (*key, n, case['net'], count, ties, denom)


if __name__ == '__main__':
    assert tail([0] * 16) == (65536, 65536, 65536)
    assert tail([1] * 16) == (1, 1, 65536)
    assert tail([-1] * 16) == (65536, 1, 65536)
    assert tail([1, -1, 0]) == (6, 4, 8)
    for record in sorted(reconstruct()):
        print(*record, sep=' | ')
