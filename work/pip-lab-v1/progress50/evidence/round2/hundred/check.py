"""First/latest 100 closed lots. The shorter restarts supply counts only."""
import csv, hashlib, sys
from collections import defaultdict
from decimal import Decimal as D, getcontext
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
getcontext().prec = 50
root = Path(__file__).resolve().parents[3]
keys = [(r, c, s) for r in ('original', 'robustness/omit_jump', 'costs/impulse')
        for c in ('0', '200') for s in ('all', 'recent')]

def load(name, sha):
    p = root / name
    with p.open('rb') as f:
        assert hashlib.file_digest(f, 'sha256').hexdigest() == sha
    data = {k: [] for k in keys}
    with p.open(encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            k = r['rule'], r['micro'], r['span']
            if k in data:
                data[k].append(r)
    return data

sales = load('Sales.csv', 'bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925')
monthly = load('evidence/calculator/AccountsMonthly.csv', '7d685ab9bf7f92ac010d3bbf3f8bb597902e051a9db413bf9c5e22c1256495cd')

def gain(r):
    return D(r['credit']) - D(r['debit'])

for k, rows in sales.items():
    rows.sort(key=lambda r: r['exit'])
    groups = defaultdict(list)
    cash, last = D(8), ''
    for r in rows:
        assert last < r['entry'] <= r['exit'] and r['exit'].endswith('Z')
        last = r['exit']
        cash += gain(r)
        assert gain(r) == D(r['net']) and cash == D(r['settled'])
        groups[last[:7]].append(r)
    assert rows and monthly[k] and len({m['month'] for m in monthly[k]}) == len(monthly[k])
    for m in monthly[k]:
        group = groups.pop(m['month'], [])
        assert m['account_resolved'] == '1' and len(group) == int(m['sales'])
        assert sum(map(gain, group)) == D(m['closed_net'])
    assert not groups and cash == D(monthly[k][-1]['cash'])

def block(rows):
    assert len(rows) == 100
    net = sum(map(gain, rows))
    assert net == D(rows[-1]['settled']) - D(rows[0]['settled']) + D(rows[0]['net'])
    return rows[0]['exit'], rows[-1]['exit'], net, sum(gain(r) > 0 for r in rows)

writer = csv.writer(sys.stdout, lineterminator='\n')
writer.writerow('rule micro full_sales shared_sales restart_sales first_from first_to first_net first_wins latest_from latest_to latest_net latest_wins'.split())
for rule, fee, span in keys:
    if span != 'all':
        continue
    rows = sales[rule, fee, span]
    first, latest = rows[:100], rows[-100:]
    overlap = len({r['exit'] for r in first} & {r['exit'] for r in latest})
    assert overlap == max(0, 200-len(rows))
    writer.writerow((rule, fee, len(rows), overlap, len(sales[rule, fee, 'recent']), *block(first), *block(latest)))
print(sum(map(len, sales.values())), 'sales checked against', sum(map(len, monthly.values())), 'account-months', file=sys.stderr)
