"""PIP-464. Pin approved inputs and measure full pre-admission demand."""
import csv
import hashlib
import io
import json
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import runpy
import sys

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.no_site and
        sys.flags.isolated and sys.dont_write_bytecode):
    raise SystemExit('Use Python 3.12 -B -I -S')

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
OLD = LAB / 'relay128/ideas'
DATA = LAB / 'live33/dataset'
FROZEN = '5e3e9ff4d4101f399a9dff42fe4b3e207af060de2f8c2d4e3bf186177a78deb8'
RELEASE = '9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974'
NOVEL = '8a3909c042576166d29a5f6e7325132489887dfd403766a871551b61def398d0'
RULES = LAB / 'teams/quantity_hold/Rules.json'
TERMS = '92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e'
ARCHIVES = {
    'progress50/ideas/round59/recovery/Hours.csv':
        'b3bbd9bd15aaee94d78063784a79958e4702e1e2efed506874f421a28e6b4234',
    'progress50/robustness/round61/extension/Delta.csv':
        'b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171'}
FEEDS = ('kucoin', 'binance')
WINDOWS = ('full', 'restart')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(path, expected):
    assert sha(path.read_bytes()) == expected, str(path)


def pack(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=True, default=str) + '\n').encode()


def proof(name, data, create=False):
    path = HERE / name
    if create:
        with path.open('xb') as f:
            f.write(data)
    assert data == path.read_bytes(), name
    return sha(data)


def load(path):
    return json.loads(path.read_bytes())


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def table(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def init():
    check(HERE / 'Freeze.md', FROZEN)
    check(HERE / 'residual/Novelty.json', NOVEL)
    check(OLD / 'Result.json', RELEASE)
    check(RULES, TERMS)
    release = load(OLD / 'Result.json')
    assert release['verified'] and release['id'] == 'PIP-440'
    for name in ('breadth/Schedule.csv','retest/primary.py','retest/New.csv','retest/Usage.csv',
                 'Sales.csv','Reviews.csv','Accounts.csv'):
        check(OLD / name, release['files'][name])
    e = runpy.run_path(str(OLD / 'retest/primary.py'))
    t = e['epoch']
    starts = dict(full=t('2025-08-01T00:00Z'), restart=t('2026-08-01T00:00Z'))
    end = t('2026-12-01T00:00Z')
    seq = {f: {} for f in FEEDS}
    for r in read(OLD / 'breadth/Schedule.csv'):
        s, d, sym = r['feed'], t(r['decision']), r['symbol']
        hold = e['duration'](sym, int(r['rising']))
        assert hold == int(r['hours'] or 0) and d not in seq[s]
        seq[s][d] = sym, hold
    for f in FEEDS:
        assert list(seq[f]) == list(range(starts['full'], end, 21600))
    return e, starts, end, seq


def digest_grid(grid):
    raw = ''.join(','.join(k) + '\n' for k in sorted(grid)).encode()
    return dict(count=len(grid), sha256=sha(raw))


def tape(e, starts, end, seq):
    available = {}
    for file, pin in ARCHIVES.items():
        path = LAB / file
        check(path, pin)
        for r in read(path):
            k = r['feed'], r['symbol'], r['hour']
            assert k not in available, k
            available[k] = (r, file)
    paths = []
    union = set()
    for window, start in starts.items():
        for s in FEEDS:
            chosen = {t: v for t,v in seq[s].items() if t >= start}
            for x in FEEDS:
                grid = e['coverage']({x:chosen}, end)
                wanted = {(f,sym,e['stamp'](t)) for (f,sym),values in grid.items() for t in values}
                assert wanted <= available.keys()
                sources = Counter(available[k][1] for k in sorted(wanted))
                paths.append(dict(window=window, signal=s, execution=x,
                                  **digest_grid(wanted), sources=dict(sorted(sources.items()))))
                union.update(wanted)
    spans = {}
    for f,sym,label in union:
        spans.setdefault((f,sym),set()).add(e['epoch'](label))
    book = e['market']((available[k][0] for k in sorted(union)), spans)
    doc = dict(id='PIP-464', freeze=FROZEN, original=RELEASE, novelty=NOVEL,
               archives=ARCHIVES, demand='Sorted unique execution,symbol,hour records with LF and no header for all appointments before admission.',
               paths=paths, union=digest_grid(union), missing=0, collisions=0)
    return doc,book


if __name__ == '__main__':
    assert sys.argv[1:] in ([],['create'])
    doc, _ = tape(*init())
    print(proof('Demand.json', pack(doc), len(sys.argv)==2), doc['union'])
