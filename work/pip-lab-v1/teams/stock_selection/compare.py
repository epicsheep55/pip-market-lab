"""Reconcile independent PIP-246 run, cash paths, monthly marks, and selections."""
from pathlib import Path
import csv
import io
import json
import math
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import HERE, SOURCE, LOCK, OUT, REMOVE, PAIRS, check_original, read, sha, require, freeze, pack

REVIEW = HERE / 'independent'
EXPECTED = 'bd1fee63e735423dd67fc7b55fb93b6a6e7fd536405ab6c55f327b417ad17218'


def verified():
    receipt = read(OUT / 'Evidence.json')
    require(sha(receipt) == EXPECTED and json.loads(receipt)['seal'] == sha(read(LOCK)), 'result receipt')
    require(json.loads(read(LOCK))['files'] == check_original(), 'study seal')
    for name, digest in json.loads(receipt)['files'].items():
        require(sha(read(OUT / (name + '.csv'))) == digest, f'result file {name}')


def records(name, folder=OUT):
    return list(csv.DictReader(io.StringIO(read(folder / (name + '.csv')).decode('ascii'))))


def compare():
    verified()
    result = read(REVIEW / 'Results.json')
    for name, digest in json.loads(result)['hashes'].items():
        base = SOURCE if name in ('Adjusted.csv', 'Portfolio.md') else REVIEW
        require(sha(read(base / name)) == digest, f'independent change {name}')
    strategies = set(PAIRS) | {'spy', 'qqq', 'equal', 'prior'} | {'prior_' + k for k in REMOVE}
    check = dict(lead=EXPECTED, review=sha(result), reviewer_code=sha(read(REVIEW / 'returns.py')),
                 comparison_code=sha(read(HERE / 'compare.py')), independent_keys=sorted(strategies))
    for table, other, key, field_pairs, expected in [
        ('Accounts', 'Paths', ('cost', 'start', 'months'), [('cash', 'cash'), ('drawdown', 'drawdown')], 8260),
        ('Months', 'Monthly', ('cost', 'month'),
         [('closing', 'cash')] + [(v, v) for v in ('net', 'drawdown', 'fees', 'buys', 'sales', 'closures')], 8820)
    ]:
        def index(rows, who):
            mapping = {}
            for row in rows:
                if who == 'strategy' and (row['mode'] != 'retain' or row[who] not in strategies or row['cost'] == 'lower'):
                    continue
                addr = (row[who],) + tuple(row[s] for s in key)
                require(addr not in mapping, f'duplicate {addr}')
                mapping[addr] = row
            return mapping
        left, right = index(records(table), 'strategy'), index(records(other, REVIEW), 'key')
        require(left.keys() == right.keys() and len(left) == expected, 'scope of comparison')
        errors = {}
        for field, second in field_pairs:
            diff = [abs(float(left[k][field]) - float(right[k][second])) for k in left]
            limit = 1e-8 if field == 'drawdown' else 1e-5
            require(all(math.isfinite(v) for v in diff) and max(diff) < limit, f'replication error {field}')
            errors[field] = max(diff)
        check[table] = dict(paired=len(left), maximum_errors=errors)
    selected = {s for s in strategies if s.startswith('prior')}
    lead = {(r['key'], r['effective'][:4], r['first'], r['signal'], r['top'], r['second'])
            for r in records('Signals') if r['key'] in selected}
    other = {tuple(r.values()) for r in records('Picks', REVIEW)}
    require(lead == other and len(other) == 44, 'annual decisions')
    check['annual_decisions'] = len(other)
    print('replication', freeze(HERE / 'Match.json', pack(check)))
    print(json.dumps(check['Accounts']), json.dumps(check['Months']))


if __name__ == '__main__':
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site, '3.12 -B -I -S')
    compare()
