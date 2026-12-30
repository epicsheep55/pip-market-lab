"""PIP-454. Verify the settled-month comparison. No execution simulation."""
import csv
from decimal import Decimal as D
import hashlib
import io
from itertools import product
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
SWITCH = 'relay128/ideas/'
FIXED = 'progress50/ideas/round47/'
CASES = list(product(('full', 'restart'), ('kucoin', 'binance'), ('0', '200')))
CALENDAR = [f'{year}-{month:02}' for year in (2025, 2026) for month in range(1, 13)
            if (2025, 8) <= (year, month) <= (2026, 11)]
MONTHS = {'full': CALENDAR, 'restart': CALENDAR[-4:]}


def require(condition, reason):
    if not condition:
        raise ValueError(f'PIP-454 mismatch: {reason}')


def index(rows, monthly=False):
    result = {}
    for row in rows:
        key = (row['window'], row['feed'], row['micro'])
        if monthly:
            key += (row['month'],)
        require(key not in result, ('duplicate', key))
        result[key] = row
    expected = {k + (m,) for k in CASES for m in MONTHS[k[0]]} if monthly else set(CASES)
    require(set(result) == expected, ('absent or extra keys', set(result) ^ expected))
    return result


def verify_account(account, sales, net):
    for field in ('missing', 'unresolved', 'outstanding_debit'):
        require(D(account[field]) == 0, field)
    require(not account['problem'] and sales == int(account['sales']), 'coverage')
    require(D(8) + net == D(account['cash']) == D(account['remaining_cash']), 'settled cash')


def compare(key, switched, fixed, switch_accounts, fixed_accounts, shared):
    window, feed, micro = key
    differences = {}
    sales = [0, 0]
    net = [D(0), D(0)]
    carry = [D(0), D(0)]
    for month in MONTHS[window]:
        current = key + (month,)
        s, f = switched[current], fixed[current]
        for name in ('sales', 'net', 'debit_in', 'debit_out'):
            require(D(s['original_' + name]) == D(f['new_' + name]), current)
        for i, (row, prefix) in enumerate(((s, 'delayed_'), (f, 'new_'))):
            count = int(row[prefix + 'sales'])
            gain = D(row[prefix + 'net'])
            require(count >= 0 and gain.is_finite() and (count or gain == 0), current)
            require(D(row[prefix + 'debit_in']) == carry[i], current)
            carry[i] = D(row[prefix + 'debit_out'])
            sales[i] += count
            net[i] += gain
        diff = D(s['delayed_net']) - D(f['new_net'])
        require(diff == D(s['delta']), current)
        differences[month] = diff
    require(carry == [0, 0], 'unclosed principal')
    verify_account(switch_accounts[key], sales[0], net[0])
    verify_account(fixed_accounts[key], sales[1], net[1])
    values = list(differences.values())
    total = sum(values)
    require(total == net[0] - net[1] == D(shared[key]['total_delta']), key)
    peak = max([D(0)] + values)
    best = min((m for m, v in differences.items() if v > 0 and v == peak), default=None)
    residual = sum(v for m, v in differences.items() if m != best)
    require(residual == total - peak, 'retained difference')
    return dict(window=window, feed=feed, micro=int(micro), months=len(values),
                wins=sum(v > 0 for v in values), ties=values.count(0),
                losses=sum(v < 0 for v in values), median=median(values),
                total=total, peak_month=best, peak_difference=peak, residual=residual)


def build():
    require(sys.version_info[:2] == (3, 12), 'requires Python 3.12')
    hashes = {}

    def read(path):
        data = (LAB / path).read_bytes()
        hashes[path] = hashlib.sha256(data).hexdigest()
        return data.decode('utf-8-sig')

    def table(path):
        return index(csv.DictReader(io.StringIO(read(path))), path.endswith('Monthly.csv'))

    source = (table(SWITCH + 'Monthly.csv'), table(FIXED + 'Monthly.csv'),
              table(SWITCH + 'Accounts.csv'), table(FIXED + 'Accounts.csv'),
              index(json.loads(read('relay128/operator/Shared.json'))['hold_changes']['rows']))
    rows = [compare(key, *source) for key in CASES]
    return dict(study='PIP-454', units='USD', micro='extra millionths of USD per side',
                basis='PIP-440 minus PIP-388 fixed 24h, booked net by UTC exit month. Remove the largest positive paired difference once, earliest tie, no replacement.',
                scope='16 full months from 2025-08 and 4 overlapping restart months from 2026-08. Fees retained. Descriptive only.',
                paired_month_rows=len(source[0]), missing_month_rows=0, missing_prices=0,
                unresolved_sales=0, fresh_sales=0, rows=rows, sha256=hashes)


def serialized():
    return json.dumps(build(), indent=2, default=str, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Result.json').read_text(encoding='utf-8'), 'Result.json')
    print('PIP-454 verified all eight comparisons on 80 paired account months.')
