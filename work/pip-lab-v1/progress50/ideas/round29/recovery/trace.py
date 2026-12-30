"""Check archived identities and deduplicate by venue, extra fee, UTC, asset and cap."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import csv
import hashlib
import io
import json
import runpy

here = Path(__file__).resolve().parent
study = here.parent
prices = here.parents[2]/'robustness/round29'
agreement = '705053a7a98842c46a4532e211da7062e65015ad9686dd2d83cb8294236ebb59'
median = 'b9d8c4c4ca296ac684da77de0004e45c2cc40fe73a610e28ea991b548f75f990'
assert hashlib.sha256((here/'audit.py').read_bytes()).hexdigest() == '6d823a165da740ff2f813a2fea9069fa3ffd1cf247dac20ca2071df7bd568e3e'
a = runpy.run_path(str(here/'audit.py'))
check, rows = a['check'], a['rows']
evidence = json.loads(check(prices/'median_day/Check.json', median))
report = json.loads(check(study/'Agreement.json', agreement))
primary = json.loads(check(study/'retest/Receipt.json', report['primary']))
shared, archive, picks, controls = a['inventory']()
used, new, _ = a['challenge'](study, agreement, shared, archive, picks, controls)
assert not new and report['newly_priced'] == 0


def key(row):
    return row['feed'], int(row['micro']), row['decision'], row['symbol'], D(row.get('cap', '.62'))


offered = {key(r): r for r in rows(prices/'Opportunities.csv', a['OFFERED'])}
supplement = [r for r in offered.values() if r['origin'] == 'new']
assert len(supplement) == evidence['checked'] == 611
for feed, expected in evidence['feeds'].items():
    assert Counter(r['status'] for r in supplement if r['feed'] == feed) == expected
assert Counter(r['status'] for r in supplement) == {s: evidence[s] for s in ('ok', 'close', 'open')}
assert sum(r['reason'] == 'stop' for r in supplement) == evidence['stops']
by_start = {'full': {}, 'restart': {}}
origins = Counter()
for r in rows(study/'Reviews.csv', report['files']['Reviews.csv']):
    if r['status'] not in ('close', 'open', 'bought'):
        continue
    k = key(r)
    win = by_start[r['window']]
    assert k not in win and k in used and used[k][0] == r['status']
    win[k] = r['status']
    origins[offered[k]['origin']] += 1
assert origins == primary['shared_origins']
assert by_start['restart'].items() <= by_start['full'].items()
assert by_start['full'].keys() == used.keys()
funded = [key(r) for r in rows(study/'Sales.csv', report['files']['Sales.csv'])]
assert len(funded) == report['verified']['Sales']
assert set(funded) == {k for k, record in used.items() if record[0] == 'bought'}
assert sum(origins.values()) == sum(report['pricing'].values())

buf = io.StringIO(newline='')
w = csv.writer(buf, lineterminator='\n')
w.writerow(('origin', 'available', 'lookups', 'restart_repeats', 'unique_used', 'funded',
            'refused_close', 'refused_open', 'unused'))
for group, labels in [('prior_studies', set(a['ORDER'])), ('other_archive', {'archive'}),
                      ('supplemental', {'new'}), ('total', {r['origin'] for r in offered.values()})]:
    pool = {k for k, r in offered.items() if r['origin'] in labels}
    unique = pool & used.keys()
    repeats = pool & by_start['restart'].keys()
    counts = Counter(used[k][0] for k in unique)
    assert len(unique) + len(repeats) == sum(origins[s] for s in labels)
    w.writerow((group, len(pool), len(unique) + len(repeats), len(repeats), len(unique),
                counts['bought'], counts['close'], counts['open'], len(pool) - len(unique)))
out = here/'Trace.csv'
if not out.exists():
    with out.open('xb') as stream:
        stream.write(buf.getvalue().encode('ascii'))
assert out.read_bytes() == buf.getvalue().encode('ascii')
print(buf.getvalue())
