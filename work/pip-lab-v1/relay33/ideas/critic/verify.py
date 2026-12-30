"""PIP-452. Read-only settlement check on the sealed independent PIP-440 ledgers."""
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / 'relay128/ideas/critic'
RECEIPT = '4efbf3bfff14bcbbff520f526924a7c8675a4dc18b7a6302e7020ac43da2c72d'
SCALE = 10**12
FEEDS = ('kucoin', 'binance')
CLASSES = ('same_coin_same_hold', 'same_coin_different_hold', 'different_coin',
           'kucoin_only', 'binance_only')
HOUR = timedelta(hours=1)


def read(name, expected):
    data = (SOURCE/name).read_bytes()
    assert sha256(data).hexdigest() == expected, name
    return data.decode('ascii')


def units(text):
    n = Fraction(text) * SCALE
    assert n.denominator == 1
    return n.numerator


def usd(n):
    return ('-' if n < 0 else '') + f'{abs(n)//SCALE}.{abs(n)%SCALE:012d}'.rstrip('0').rstrip('.')


def classify(k, b, index):
    if not k:
        assert b
        return CLASSES[4]
    if not b:
        return CLASSES[3]
    if k[0] != b[0]:
        return CLASSES[2]
    return CLASSES[0 if k[index] == b[index] else 1]


def report():
    rec = json.loads(read('Receipt.json', RECEIPT))
    pins = {'Receipt.json': RECEIPT, 'Coverage.json': rec['inputs']['coverage']}
    cov = json.loads(read('Coverage.json', pins['Coverage.json']))
    pins['Schedule.csv'] = cov['schedule']
    for key in ('Accounts.csv', 'Reviews.csv', 'Sales.csv'):
        pins[key] = rec['files'][key]

    def source(key):
        return csv.DictReader(StringIO(read(key, pins[key])), strict=True)

    def key(row):
        return (row['window'], int(row['micro']), row['feed'])

    account = {}
    for r in source('Accounts.csv'):
        k = key(r)
        assert k not in account and r['missing'] == r['unresolved'] == '0'
        account[k] = units(r['cash']), int(r['sales'])
    assert set(account) == {(w, m, f) for w in ('full','restart') for m in (0,200) for f in FEEDS}

    schedule = {}
    for r in source('Schedule.csv'):
        tag = r['feed'], r['decision']
        assert tag not in schedule
        schedule[tag] = r['symbol'], r['hours']
    assert len(schedule) == 3896
    bought = {k: {} for k in account}
    clocks = {k: set() for k in account}
    for r in source('Reviews.csv'):
        i, t = key(r), r['decision']
        assert t not in clocks[i]
        clocks[i].add(t)
        symbol, duration = schedule[i[2], t]
        assert r['symbol'] == symbol
        if r['status'] == 'bought':
            assert symbol and duration in ('24','72')
            bought[i][t] = (symbol, int(duration))

    # Keep the cash components separate until all funded decisions match one sale.
    lots = {k: {} for k in account}
    for r in source('Sales.csv'):
        i, t = key(r), r['decision']
        assert t not in lots[i] and t in bought[i]
        symbol, planned = bought[i][t]
        assert symbol == r['symbol']
        start, end = map(datetime.fromisoformat, (r['entry'], r['exit']))
        assert start == datetime.fromisoformat(t) + HOUR
        actual, remainder = divmod(end-start, HOUR)
        assert not remainder and 0 <= actual <= planned
        debit, credit = units(r['debit']), units(r['credit'])
        assert debit > 0 and credit > 0
        lots[i][t] = symbol, planned, actual, credit-debit
    for i, (cash, n) in account.items():
        assert lots[i].keys() == bought[i].keys() and len(lots[i]) == n
        assert sum(r[3] for r in lots[i].values()) + 8*SCALE == cash

    outcomes = []
    moved = []
    for w in ('full','restart'):
        for m in (0,200):
            ik, ib = [(w,m,f) for f in FEEDS]
            assert clocks[ik] == clocks[ib] and len(clocks[ik]) == (1948 if w=='full' else 488)
            k, b = lots[ik], lots[ib]
            n, dollars, alternate_n, alternate_value = (Counter() for _ in range(4))
            common = k.keys() & b.keys()
            all_times = k.keys() | b.keys()
            for t in sorted(all_times):
                left, right = k.get(t), b.get(t)
                amount = (left[3] if left else 0) - (right[3] if right else 0)
                group = classify(left, right, 1)
                elapsed = classify(left, right, 2)
                n[group] += 1
                dollars[group] += amount
                alternate_n[elapsed] += 1
                alternate_value[elapsed] += amount
                if group != elapsed:
                    assert t in common and left[0] == right[0]
                    moved.append([w,m,t,left[0],left[1],right[1],left[2],right[2],usd(amount)])
            assert sum(n.values()) == sum(alternate_n.values()) == len(all_times)
            assert sum(n[g] for g in CLASSES[:3]) == len(common)
            gap = account[ik][0]-account[ib][0]
            assert sum(dollars.values()) == sum(alternate_value.values()) == gap
            outcomes.append(dict(window=w,micro=m,decisions=len(all_times),
                kucoin_sales=len(k),binance_sales=len(b),gap=usd(gap),
                planned={g:[n[g],usd(dollars[g])] for g in CLASSES},
                elapsed={g:[alternate_n[g],usd(alternate_value[g])] for g in CLASSES[:2]}))
    return dict(task='PIP-452',source='relay128/ideas/critic',sha256=pins,
        basis='KuCoin minus Binance in exact USD from credits less debits, by funded UTC decision.',
        fields=['decisions','delta_usd'],cases=outcomes,
        challenge='Planned hours at the decision define the groups. Elapsed hours use exit minus entry and can reclassify common purchases without changing closing cash.',
        moved_fields=['window','micro','decision','symbol','planned_k','planned_b','elapsed_k','elapsed_b','delta_usd'],
        moved=moved,unmatched=0,fresh_sales=0,
        limit='Accounting identity on overlapping records. No causal or prospective inference.')


def render():
    return (json.dumps(report(), separators=(',',':'), ensure_ascii=True)+'\n').encode('ascii')


if __name__ == '__main__':
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Requires Python 3.12 -B -I -S')
    result = render()
    assert (HERE/'Check.json').read_bytes() == result
    print('PIP-452 verified', sha256(result).hexdigest())
