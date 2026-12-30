"""Reconcile exit-month gains and cash flows from two sealed local ledgers."""
import csv
import io
import json
import sys
from datetime import datetime as DT
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

BASE = Path(__file__).resolve().parent
LAB = BASE.parents[1]
START = D(8)
WINDOWS = {
    'early': ('2024-07-08', '2025-07-25'),
    'later': ('2025-08-01', '2026-12-28'),
    'recent': ('2026-08-01', '2026-12-28'),
}
FEES = ('0', '200')
PINS = {
    'Scope.md': 'b5fd908be07fb102e006e3056cc87e5a939f3e1661f404d29cff033531a591f2',
    'Inputs.json': '651073c5c704f19f8773b00a0c7a91aabfbd8dcc715d9906a73b130209fde33a',
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def checked():
    for name, pin in PINS.items():
        assert digest(BASE / name) == pin, name
    inputs = json.loads((BASE / 'Inputs.json').read_bytes())
    for name, pin in inputs.items():
        assert digest(LAB / name) == pin, name
    controls = json.loads((LAB / 'support/Agreement.json').read_bytes())
    new = json.loads((LAB / 'continuation/Agreement.json').read_bytes())
    assert controls['aligned'] and new['skipped_unresolved'] == 0
    receipt = LAB / 'support/Receipt.json'
    assert digest(receipt) == controls['ledger']
    prior = json.loads(receipt.read_bytes())
    for name in ('Accounts.csv', 'Sales.csv'):
        assert prior['files'][name] == inputs['support/' + name]
    for period in WINDOWS:
        for fee in FEES:
            assert prior['checks'][period + '|plurality|' + fee]['priced']
    records = {}
    for side, folder in [('c', 'continuation'), ('d', 'support')]:
        for name in ('Accounts', 'Sales'):
            rows = read_csv(LAB / folder / (name + '.csv'))
            expected = new['coverage'][name] if side == 'c' else controls[name.lower()]
            assert len(rows) == expected
            records[side, name] = [r for r in rows if r.get('strategy', 'plurality') == 'plurality'
                                    and r['micro'] in FEES and r['period'] in WINDOWS]
    return records


def date_hour(s):
    return DT.strptime(s, '%Y-%m-%dT%H:00Z')


def months(period):
    start, end = map(DT.fromisoformat, WINDOWS[period])
    first = start.replace(day=1)
    while first < end:
        next_month = first.replace(year=first.year + (first.month == 12), month=first.month % 12 + 1)
        left, right = max(start, first), min(end, next_month)
        yield dict(month=first.strftime('%Y-%m'), complete=int((left, right) == (first, next_month)),
                   start=left.date().isoformat(), end_exclusive=right.date().isoformat())
        first = next_month


def outstanding(lots, boundary):
    active = [trade for trade in lots if trade['entry'] < boundary <= trade['exit']]
    assert len(active) <= 1
    return active[0]['debit'] if active else D(0)


def reconcile(records, period, fee, side, calendar):
    def case(table):
        return [x for x in records[side, table] if (x['period'], x['micro']) == (period, fee)]
    account, = case('Accounts')
    assert int(account['unresolved']) == int(account.get('missing', 0)) == 0
    rows = case('Sales')
    assert len(rows) == int(account['sales'])
    start, end = map(DT.fromisoformat, WINDOWS[period])
    cash = START
    lots = []
    for row in rows:
        trade = {field: D(row[field]) for field in ['debit', 'credit', 'net', 'settled']}
        trade.update({field: date_hour(row[field]) for field in ['entry', 'exit']})
        assert start <= trade['entry'] <= trade['exit'] < end
        assert not lots or lots[-1]['exit'] <= trade['entry']
        assert 0 < trade['debit'] <= cash and trade['credit'] > 0
        assert trade['credit'] - trade['debit'] == trade['net']
        cash += trade['net']
        assert cash == trade['settled']
        lots.append(trade)
    assert cash == D(account['cash'])
    if side == 'd':
        assert cash - START == D(account['total_net'])
    # Compare actual debits and credits in the month against the net of lots closed.
    running, realized = START, D(0)
    for item in calendar:
        left, right = (DT.fromisoformat(item[k]) for k in ('start', 'end_exclusive'))
        opening = outstanding(lots, left)
        end_debit = outstanding(lots, right)
        buys = [x for x in lots if left <= x['entry'] < right]
        sales = [x for x in lots if left <= x['exit'] < right]
        debit = sum((x['debit'] for x in buys), D(0))
        credit = sum((x['credit'] for x in sales), D(0))
        net = sum((x['net'] for x in sales), D(0))
        assert opening + debit == sum((x['debit'] for x in sales), D(0)) + end_debit
        assert running == START + realized - opening
        running += credit - debit
        realized += net
        assert running == START + realized - end_debit
        values = dict(sales=len(sales), net=net, carried=opening, debits=debit,
                      credits=credit, open=end_debit, cash=running)
        item.update({side + '_' + k: v for k, v in values.items()})
    assert sum(row[side + '_sales'] for row in calendar) == len(lots)
    assert cash == running == START + realized
    assert not calendar[-1][side + '_open']
    return account


def summary(period, fee, calendar):
    whole = [row for row in calendar if row['complete']]
    out = dict(period=period, micro=fee, complete=len(whole), partial=len(calendar) - len(whole),
               c_positive=sum(x['c_net'] > 0 for x in whole),
               d_positive=sum(x['d_net'] > 0 for x in whole),
               better=sum(x['gap'] > 0 for x in whole),
               both=sum(x['both'] for x in whole))
    for side in ('c', 'd'):
        key = side + '_net'
        total = sum(x[key] for x in calendar)
        complete = sum(x[key] for x in whole)
        best = max((x for x in whole if x[key] > 0), key=lambda x: x[key], default=None)
        values = dict(no_sales=sum(not x[side + '_sales'] for x in whole),
                      open_boundaries=sum(x[side + '_open'] > 0 for x in calendar),
                      complete_net=complete, partial_net=total - complete, total_net=total,
                      best_month=best['month'] if best else '', best_net=best[key] if best else '',
                      complete_ex_best=complete - best[key] if best else '',
                      total_ex_best=total - best[key] if best else '',
                      complete_lost=int(0 < complete <= best[key]) if best else '',
                      total_lost=int(0 < total <= best[key]) if best else '')
        out.update({side + '_' + k: v for k, v in values.items()})
    for label in ('complete', 'total'):
        gap = out['c_' + label + '_net'] - out['d_' + label + '_net']
        out[label + '_gap'] = gap
        omitted = [x['gap'] for x in whole if x['month'] == out['c_best_month']]
        out[label + '_gap_ex_c_best'] = gap - omitted[0] if omitted else ''
    return out


def build():
    records = checked()
    monthly, totals = [], []
    for period in WINDOWS:
        for fee in FEES:
            calendar = [dict(period=period, micro=fee, **row) for row in months(period)]
            ca, da = [reconcile(records, period, fee, side, calendar) for side in ('c', 'd')]
            assert D(ca['control']) == D(da['cash'])
            for row in calendar:
                row['gap'] = row['c_net'] - row['d_net']
                row['both'] = int(row['c_net'] > 0 and row['gap'] > 0)
            aggregate = summary(period, fee, calendar)
            assert aggregate['total_gap'] == D(ca['delta'])
            assert aggregate['complete'] == dict(early=11, later=16, recent=4)[period]
            assert aggregate['partial'] == (2 if period == 'early' else 1)
            assert sum(bool(x['d_sales']) for x in calendar) == int(da['sale_months'])
            assert sum(x['d_net'] > 0 for x in calendar) == int(da['positive_months'])
            assert sum(x['d_net'] < 0 for x in calendar) == int(da['negative_months'])
            monthly.extend(calendar)
            totals.append(aggregate)
    return monthly, totals


def encode(rows):
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k: format(v, 'f') if isinstance(v, D) else v for k, v in row.items()})
    return output.getvalue().encode()


def main():
    if not __debug__ or sys.version_info[:2] != (3, 12) or sys.argv[1:] not in ([], ['create']):
        raise SystemExit('Run Python 3.12 -B -I -S compare.py [create]')
    monthly, totals = build()
    for filename, rows in [('Monthly.csv', monthly), ('Summary.csv', totals)]:
        path = BASE / filename
        raw = encode(rows)
        if sys.argv[1:] and not path.exists():
            with path.open('xb') as f:
                f.write(raw)
        assert path.read_bytes() == raw, filename
        print(filename, len(rows), digest(path))


if __name__ == '__main__':
    main()
