"""Post-score check. Replay every purchase separately without monthly cash offsets."""
import csv, json, hashlib, sys
from datetime import datetime, UTC
from decimal import Decimal, getcontext
from pathlib import Path
from itertools import product
from statistics import median

BASE = Path(__file__).resolve().parent
getcontext().prec = 60
UNIT = 10**12


def sha(p):
    return hashlib.sha256((BASE / p).read_bytes()).hexdigest()


def read(p):
    return json.loads((BASE / p).read_text(encoding='utf8'))


def write(p, obj):
    with (BASE / p).open('x', encoding='utf8', newline='\n') as f:
        json.dump(obj, f, indent=2)
        f.write('\n')


def amount(x):
    v = Decimal(x) * UNIT
    assert v == int(v)
    return int(v)


def run(rows, report):
    bp, vacancy = report['case'].split('_')
    months = sorted({row['entry_utc'][:7] for row in rows})
    pairs = {month:[[], []] for month in months}
    for row in rows:
        if row['adverse_bp'] != bp or (vacancy=='omit' and row['entry_utc']=='2025-10-01T13:00Z'):
            continue
        i = int(row['slot'])
        cost = Decimal(row['units']) * Decimal(row['buy']) * Decimal('1.001')
        credit = Decimal(row['units']) * Decimal(row['sale']) * Decimal('.999')
        assert Decimal(row['net']) == credit - cost
        assert Decimal(row['debit']) == cost and Decimal(row['credit']) == credit
        pairs[row['entry_utc'][:7]][int(row['version']=='reversed')].append((i,amount(credit-cost)))
    assert all([r[0] for r in x] == [r[0] for r in y] for x,y in pairs.values())
    states = hashlib.sha256()
    prices = []
    tested = 0
    min_pre = 8*UNIT
    for mask, blocks in enumerate(product(*pairs.values())):
        cash, low, first = 8*UNIT, 8*UNIT, 0
        for block in blocks:
            for slot, change in block:
                if cash < low:
                    low = cash
                if cash < 6200000000000 and not first:
                    first = slot
                cash += change
        tested += 1
        states.update(f'{mask},{cash},{low},{first}\n'.encode('ascii'))
        if not first:
            min_pre = min(min_pre,low)
            prices.append(cash)
    assert tested == report['schedules'] == 2**17
    assert len(prices) == report['affordable'] and min_pre == amount(report['minimum_prebuy_of_affordable'])
    assert states.hexdigest()==report['sequence_hash']
    assert prices[0]==amount(report['unchanged_cash'])
    assert median(prices)==amount(report['affordable_distribution']['median'])
    for num, label in [(prices[0],'vs_unchanged_bounds'),(8*UNIT,'vs_cash_bounds')]:
        assert report[label]['equal'][0] == prices.count(num)
        assert report[label]['above'][0] == sum(p > num for p in prices)
        assert report[label]['below'][0] == sum(p < num for p in prices)
    return {'case':report['case'], 'paths':tested, 'checks':tested*sum(len(x) for x,_ in pairs.values()),
            'sequence_hash':states.hexdigest(), 'matches':True}


if __name__ == '__main__':
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and __debug__
    include = ['verify_direct.py','Receipt.json']
    pins = {name:sha(name) for name in include}
    if sys.argv[1:] == ['seal']:
        write('CheckFreeze.json', {'utc':datetime.now(UTC).isoformat(),'sha256':pins,
              'method':'Check the saved results separately by replaying all individual purchases in binary calendar order. Compare each ordered sequence hash, including minimum pre-purchase cash, first failure, and terminal balance.'})
    else:
        assert pins == read('CheckFreeze.json')['sha256']
        assert all(sha(file)==value for file,value in read('Receipt.json')['sha256'].items())
        with (BASE / 'Rows.csv').open(encoding='ascii', newline='') as f:
            records = list(csv.DictReader(f))
        output = [run(records, case) for case in read('Results.json')['results']]
        proof = {'finished_utc':datetime.now(UTC).isoformat(), 'sha256_check_plan':sha('CheckFreeze.json'),
                 'total_prebuy_checks':sum(row['checks'] for row in output), 'results':output}
        write('Checked.json',proof)
        print(json.dumps(proof,indent=2))
