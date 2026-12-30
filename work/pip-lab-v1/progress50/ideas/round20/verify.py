"""Check the two monthly reconstructions and summarize the restart's month boundary."""
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path
import sys

if not __debug__ or sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode:
    raise SystemExit('Use Python 3.12 -B -I -S')
base = Path(__file__).resolve().parent
lead = run_path(str(base / 'months.py'))
detail, totals = lead['calculate']()
run_path(str(base / 'critic/check.py'), run_name='__main__')
read, digest, key = (lead[k] for k in ('read', 'digest', 'key'))
independent = read(base / 'critic/Months.csv')
index = {(*key(r), r['month']): r for r in independent}
assert len(index) == len(detail) == 140
for row in detail:
    other = index.pop((*key(row), row['month']))
    for field in ('complete', 'filtered', 'control', 'sales', 'open', 'cash'):
        assert row[field] == D(other[field]), (key(row), row['month'], field)
assert not index
for row in totals:
    all_rows = [r for r in independent if key(r) == key(row)]
    full = [r for r in all_rows if r['complete'] == '1']
    ahead = [r['month'] for r in full if D(r['filtered']) > D(r['control'])]
    assert len(ahead) == row['better'] and '|'.join(ahead) == row['better_months']
    best = max(full, key=lambda r: D(r['filtered']))
    assert D(best['filtered']) > 0 and best['month'] == row['best_month']
    for prefix, sample in [('full', full), ('total', all_rows)]:
        assert row[prefix+'_net'] == sum(D(r['filtered']) for r in sample)
        assert row[prefix+'_control'] == sum(D(r['control']) for r in sample)
        assert row[prefix+'_ex_best'] == sum(D(r['filtered']) for r in sample if r != best)
recent = [r for r in read(lead['NEW'] / 'Sales.csv')
          if r['period'] == 'recent' and r['mode'] == 'continuation']
for fee in ('0','200'):
    dec = [r for r in recent if r['micro'] == fee and r['exit'].startswith('2026-12')]
    nov, = [r for r in dec if r['entry'].startswith('2026-11')]
    largest = max(dec, key=lambda x: D(x['net']))
    assert D(largest['net']) > sum(D(r['net']) for r in dec)
    print('December', fee, 'carry', nov['symbol'], nov['entry'], nov['exit'], nov['debit'],
          'largest gain', largest['symbol'], largest['entry'], largest['exit'], largest['net'])
files = ['Monthly.csv','Summary.csv','months.py','verify.py','critic/Months.csv','critic/check.py']
report = dict(matched_months=len(detail), matched_summaries=len(totals),
              sales=sum(r['sales'] for r in detail),
              open_boundaries=sum(r['open'] > 0 for r in detail),
              sha256={name: digest(base / name) for name in files})
path = base / 'Agreement.json'
raw = (json.dumps(report, indent=2, sort_keys=True)+'\n').encode()
if sys.argv[1:] == ['create'] and not path.exists():
    with path.open('xb') as fp:
        fp.write(raw)
assert path.read_bytes() == raw
print('Agreement', digest(path))
