"""Compare the filtered sales to the saved, exit-matched UTC month controls."""
import csv
import io
import json
import sys
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW = HERE.parents[1] / 'feasible'
OLD = HERE.parent / 'round17'


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def tables():
    assert digest(NEW / 'Receipt.json') == 'deec620551be221ad6e80aec6213241fd05925615f964c4f271d9a07a74f957c'
    assert digest(OLD / 'Agreement.json') == 'a60ee9853aee74fc4b0c4c0adf53c682362160416aea71a2b14833b32c8df46d'
    receipt = json.loads((NEW / 'Receipt.json').read_bytes())
    controls = json.loads((OLD / 'Agreement.json').read_bytes())
    assert digest(OLD / 'Monthly.csv') == controls['sha256']['Monthly.csv']
    raw = read(OLD / 'Monthly.csv')
    assert len(raw) == controls['matched_months'] == 70
    assert not any(receipt['passed'].values())
    source = {}
    for kind in ('Sales', 'Accounts'):
        name = kind + '.csv'
        assert digest(NEW / name) == receipt['files'][name]
        source[kind] = read(NEW / name)
        assert len(source[kind]) == receipt['lengths'][kind]
    return raw, source['Sales'], source['Accounts']


def stamp(s):
    return datetime.strptime(s, '%Y-%m-%dT%H:00Z')


def key(r):
    return r['period'], r['mode'], r['micro']


def compare(account, rows, prior):
    p, mode, fee = key(account)
    side = {'daily': 'd', 'continuation': 'c'}[mode]
    assert account['missing'] == account['unresolved'] == '0'
    assert len(rows) == int(account['sales'])
    changes = defaultdict(lambda: D(0))
    sold = defaultdict(list)
    carry = {}
    settled = D(8)
    start = datetime.fromisoformat(prior[0]['start'])
    end = datetime.fromisoformat(prior[-1]['end_exclusive'])
    prev = None
    for trade in rows:
        entry, sale = map(stamp, [trade['entry'], trade['exit']])
        assert start <= entry <= sale < end and (prev is None or entry > prev)
        prev = sale
        debit, credit, net = [D(trade[k]) for k in ('debit', 'credit', 'net')]
        assert 0 < debit <= settled and credit > 0 and credit - debit == net
        settled += net
        assert settled == D(trade['settled'])
        changes[trade['entry'][:7]] -= debit
        changes[trade['exit'][:7]] += credit
        sold[trade['exit'][:7]].append(net)
        for ref in prior:
            boundary = datetime.fromisoformat(ref['end_exclusive'])
            if entry < boundary <= sale:
                assert ref['month'] not in carry
                carry[ref['month']] = trade
    assert settled == D(account['cash'])
    result = []
    liquid, realized, control, old_open, pending = D(8), D(0), D(0), D(0), D(0)
    for ref in prior:
        m = ref['month']
        open_lot = carry.get(m, {})
        outstanding = D(open_lot.get('debit', '0'))
        net = sum(sold[m], D(0))
        baseline = D(ref[side + '_net'])
        liquid += changes[m]
        realized += net
        control += baseline
        assert changes[m] == net + pending - outstanding
        assert liquid == 8 + realized - outstanding
        assert old_open == D(ref[side + '_carried'])
        old_open = D(ref[side + '_open'])
        assert 8 + control - old_open == D(ref[side + '_cash'])
        result.append(dict(period=p, mode=mode, micro=fee, month=m, complete=int(ref['complete']),
                           filtered=net, control=baseline, gap=net-baseline, better=int(net > baseline),
                           sales=len(sold[m]), carried=pending, open=outstanding, cash=liquid,
                           open_symbol=open_lot.get('symbol', ''), open_entry=open_lot.get('entry', ''),
                           open_exit=open_lot.get('exit', ''), control_open=old_open))
        pending = outstanding
    assert not pending and not old_open and liquid == settled
    assert 8 + control == D(account['control']) and realized-control == D(account['delta'])
    assert sum(r['sales'] for r in result) == len(rows)
    return result


def summarize(rows):
    period, mode, fee = key(rows[0])
    full = [r for r in rows if r['complete']]
    assert len(full) == {'early': 11, 'later': 16, 'recent': 4}[period]
    winners = [r['month'] for r in full if r['better']]
    best = max((r for r in full if r['filtered'] > 0), key=lambda r: r['filtered'], default=None)
    net = sum(r['filtered'] for r in full)
    total = sum(r['filtered'] for r in rows)
    return dict(period=period, mode=mode, micro=fee, complete=len(full), better=len(winners),
                better_months='|'.join(winners), positive=sum(r['filtered'] > 0 for r in full),
                both=sum(r['better'] and r['filtered'] > 0 for r in full),
                full_net=net, full_control=sum(r['control'] for r in full), partial_net=total-net,
                total_net=total, total_control=sum(r['control'] for r in rows),
                best_month=best['month'] if best else '', best_net=best['filtered'] if best else '',
                full_ex_best=net-best['filtered'] if best else '',
                total_ex_best=total-best['filtered'] if best else '',
                boundaries_open=sum(r['open'] > 0 for r in rows))


def store(name, rows):
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k: format(v, 'f') if isinstance(v, D) else v for k, v in row.items()})
    raw = out.getvalue().encode('utf-8')
    path = HERE / name
    if sys.argv[1:] == ['create'] and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes() == raw
    print(name, len(rows), digest(path))


def calculate():
    months, sales, accounts = tables()
    keys = {(p,m,f) for p in ('early','later','recent') for m in ('daily','continuation') for f in ('0','200')}
    assert {key(r) for r in accounts} == {key(r) for r in sales} == keys
    assert len(accounts) == len(keys)
    detail, summary = [], []
    for account in accounts:
        p, mode, charge = key(account)
        rows = [r for r in sales if key(r) == key(account)]
        prior = [r for r in months if r['period'] == p and r['micro'] == charge]
        rows = compare(account, rows, prior)
        detail.extend(rows)
        summary.append(summarize(rows))
    assert len(detail) == 140
    store('Monthly.csv', detail)
    store('Summary.csv', summary)
    return detail, summary


if __name__ == '__main__':
    if not __debug__ or sys.version_info[:2] != (3,12) or sys.argv[1:] not in ([], ['create']):
        raise SystemExit('Run with Python 3.12 -B -I -S months.py [create]')
    calculate()
