"""Rebuild both analyses and compare all common fields exactly."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent


def records(name, fields):
    with (ROOT / name).open(newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    indexed = {tuple(row[k] for k in fields): row for row in rows}
    assert len(indexed) == len(rows)
    return indexed


def run():
    if not __debug__ or sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode:
        raise SystemExit('Requires Python 3.12 -B and assertions')
    make = sys.argv[1:] == ['create']
    assert make or not sys.argv[1:]
    sys.argv = [sys.argv[0]]
    runpy.run_path(str(ROOT / 'compare.py'), run_name='__main__')
    runpy.run_path(str(ROOT / 'critic/challenge.py'), run_name='__main__')
    key = ('period', 'micro')
    dates = key + ('month',)
    a = records('Monthly.csv', dates)
    b = records('critic/Months.csv', dates)
    assert len(a) == 70 and a.keys() == b.keys()
    for k, row in a.items():
        for field, val in b[k].items():
            if field not in dates:
                assert D(val) == D(row[field]), (k, field)
        assert D(row['gap']) == D(row['c_net']) - D(row['d_net'])
        assert int(row['both']) == (D(row['c_net']) > max(0, D(row['d_net'])))
    totals = records('Summary.csv', key)
    audit = records('critic/Sensitivity.csv', key)
    assert len(totals) == 6 and totals.keys() == audit.keys()
    for k, row in totals.items():
        mapped = dict(period=k[0], micro=k[1], complete=row['complete'], positive=row['c_positive'],
                      ahead=row['better'], both=row['both'], c_best=row['c_best_month'],
                      d_best=row['d_best_month'])
        calendar = [r for month, r in b.items() if month[:2] == k]
        whole = [r for r in calendar if r['complete'] == '1']
        assert len(calendar) - len(whole) == int(row['partial'])
        assert sum(D(r['d_net']) > 0 for r in whole) == int(row['d_positive'])
        for side in ('c', 'd'):
            assert int(row[side+'_open_boundaries']) == sum(D(r[side+'_open']) > 0 for r in calendar)
            assert int(row[side+'_no_sales']) == sum(int(r[side+'_sales']) == 0 for r in whole)
            partial = sum(D(r[side+'_net']) for r in calendar if r['complete'] == '0')
            assert D(row[side+'_partial_net']) == partial
            assert D(row[side+'_best_net']) == max(D(r[side+'_net']) for r in whole)
        for src, dst in [('total', 'whole'), ('complete', 'full')]:
            for side in ('c', 'd'):
                for suffix, label in [('net', ''), ('ex_best', '_less'), ('lost', '_flip')]:
                    mapped[dst+'_'+side+label] = row[side+'_'+src+'_'+suffix]
            before = D(row[src+'_gap'])
            after = D(row[src+'_gap_ex_c_best'])
            mapped[dst+'_lead'] = before
            mapped[dst+'_lead_less'] = after
            mapped[dst+'_d_same'] = D(row['c_'+src+'_ex_best']) - after
            mapped[dst+'_lead_flip'] = int(before > 0 >= after)
        assert mapped.keys() == audit[k].keys()
        for field, val in audit[k].items():
            if field in ('period', 'micro', 'c_best', 'd_best'):
                assert mapped[field] == val, (k, field)
            else:
                assert D(mapped[field]) == D(val), (k, field)
    files = ['Scope.md', 'Inputs.json', 'compare.py', 'verify.py', 'Monthly.csv', 'Summary.csv',
             'critic/challenge.py', 'critic/Months.csv', 'critic/Sensitivity.csv']
    counts = {s: dict(sales=sum(int(x[s+'_sales']) for x in a.values()),
                      pending_boundaries=sum(D(x[s+'_open']) > 0 for x in a.values()),
                      no_sales=sum(int(x[s+'_sales']) == 0 for x in a.values())) for s in ('c', 'd')}
    receipt = dict(matched_months=len(a), matched_summaries=len(totals), counts=counts,
                   sha256={p: sha256((ROOT / p).read_bytes()).hexdigest() for p in files})
    dest = ROOT / 'Agreement.json'
    data = (json.dumps(receipt, indent=2, sort_keys=True)+'\n').encode()
    if make and not dest.exists():
        with dest.open('xb') as f:
            f.write(data)
    assert dest.read_bytes() == data
    print('Exact agreement', counts, sha256(data).hexdigest())


if __name__ == '__main__':
    run()
