"""PIP-360. Attach historical closes and opens only to funded daily purchases."""
import csv
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / 'round29'))
from ceilings import CASES, OWNERS, calendar
from opportunities import guard
from stress import decode, pinned, require

H = 3600
HOURS = (1, 4, 12, 24)
PINS = {
    'robustness/round37/Scope.md': '0bad358b747de5c04a5f097b1253eb57e043a462d89f040466530c6daa2e26c7',
    'source/Sales.csv': '36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2',
    'robustness/round35/Marks.csv': '66bfdbb5dc5de3f72e4a9bbd3fdfe1705b0fd5dc4884e4dbdb3919743f661ebd',
    'robustness/round35/Cohorts.csv': '977ffbccce7ebe1f1b67ed8aeb8fee8f77370e5df1668923b67dbc3e7c42cdf0',
    'ideas/round35/breadth/Hours.csv': '2a00a2c7861a9e3021d656fad15fc878c84c1422455bba79d87a6755e8ee0332',
    'ideas/round35/breadth/extract.py': 'fea1a3d1a5fde8cea00e24393b5653247c73d41f9445745f2e0eda2b10312906',
    'ideas/round35/critic/Coverage.json': '8f12b87df32ce462ed940ade56c5c75a3dab2288fce4aa87c9585074d28927f4',
}


def packed(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('ascii')


def table(rows):
    buf = StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=tuple(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode('ascii')


def digest(blob):
    return sha256(blob).hexdigest()


def stamp(text):
    t = datetime.fromisoformat(text)
    require(t.tzinfo == UTC and t.strftime('%Y-%m-%dT%H:00Z') == text, 'unaligned time')
    return int(t.timestamp())


def appointments():
    guard()
    for name, pin in PINS.items():
        pinned(ROOT / name, pin)
    _, _, _, _, cases, _ = calendar()
    marks = {}
    for m in decode(pinned(ROOT / 'robustness/round35/Marks.csv', PINS['robustness/round35/Marks.csv'])):
        key = tuple(m[k] for k in ('feed', 'micro', 'decision', 'symbol'))
        group = marks.setdefault(key, {})
        h = int(m['horizon'])
        require(h in HOURS and h not in group, 'bad mark')
        group[h] = m
    requests, used = set(), set()
    for (w, feed, micro), rows in cases.items():
        last = 0
        for row in rows:
            d = stamp(row['decision'])
            require(d % (6*H) == 0 and d > last and d+H == stamp(row['entry']), 'bad clock')
            last = stamp(row['exit'])
            key = feed, micro, row['decision'], row['symbol']
            used.add(key)
            group = marks[key]
            require(set(group) == set(HOURS) and all(
                m[f] == row[f] for f in ('entry','buy','units','debit') for m in group.values()),
                'changed holding')
            row['marks'] = group
            requests.add((feed, row['symbol'], d))
    require(used == set(marks) and len(marks) == 809 and len(requests) == 407, 'wrong appointments')
    return cases, requests


def freeze(cases, requests):
    sources = ('robustness/round29/ceilings.py', 'robustness/round29/opportunities.py',
               'robustness/round25/stress.py', 'robustness/round37/pre.py',
               'ideas/round25/critic/check.py')
    programs = {name: digest((ROOT / name).read_bytes()) for name in sources}
    for owner in OWNERS:
        name = 'robustness/round37/' + owner + '/module.py'
        programs[name] = digest((ROOT / name).read_bytes())
    return packed({'id':'PIP-360', 'inputs':PINS, 'programs':programs,
                   'rows': {'|'.join(k):len(cases[k]) for k in CASES},
                   'appointments':len(requests), 'calendar':digest(packed(sorted(requests))),
                   'hours_from_decision':[-2,-1,0,1], 'fixed_holds':HOURS,
                   'fresh':0, 'missing':'withhold and stop, no substitutions'})


def history(requests):
    lib = run_path(str(ROOT / 'ideas/round35/breadth/extract.py'))
    needed = {(feed, s, d+i*H) for feed, s, d in requests for i in (-2,-1,0,1)}
    require(len(needed) == 4*len(requests), 'overlapping requests')
    book = {}
    name = 'ideas/round35/breadth/Hours.csv'
    for hour in decode(pinned(ROOT/name, PINS[name])):
        key = hour['feed'], hour['symbol'], stamp(hour['hour'])
        if key in needed:
            require(key not in book, 'repeated archive hour')
            book[key] = (hour['open'], hour['close'])
    reused = len(book)
    require(all((feed,s,d+H) in book for feed,s,d in requests), 'entry open unavailable')
    for feed in lib['FEEDS']:
        grid = {symbol:set() for symbol in lib['SYMS']}
        for f,s,t in needed - book.keys():
            if f == feed:
                grid[s].add(t)
        for s,t,prices in lib[feed](grid):
            key = feed,s,t
            require(key in needed and key not in book, 'extra or repeated hour')
            op, _, close = lib['check_prices'](*prices)
            book[key] = op,close
    require(book.keys() == needed, 'missing required bar')
    appointments = []
    for feed,s,d in sorted(requests):
        bars = [book[feed,s,d+i*H] for i in (-2,-1,0,1)]
        c2, c1, (o0,c0), o1 = bars[0][1], bars[1][1], bars[2], bars[3][0]
        require(all(D(v).is_finite() and D(v) > 0 for v in (c2,c1,o0,c0,o1)), 'bad price')
        appointments.append(dict(feed=feed, symbol=s, decision=lib['iso'](d),
                                 previous_bar=lib['iso'](d-2*H), signal_bar=lib['iso'](d-H),
                                 entry=lib['iso'](d+H), c2=c2, c1=c1, o0=o0, c0=c0, o1=o1))
    return appointments, dict(reused=reused, from_archive=len(book)-reused, missing=0)


def build():
    cases, requests = appointments()
    require(freeze(cases,requests) == (HERE/'Freeze.json').read_bytes(), 'prior commitment changed')
    raw, counts = history(requests)
    index = {(r['feed'],r['symbol'],r['decision']): r for r in raw}
    for (_,feed,_), rows in cases.items():
        for row in rows:
            item = index[feed,row['symbol'],row['decision']]
            require(row['entry'] == item['entry'], 'misaligned entry')
            row.update({k:item[k] for k in ('c2','c1','o0','c0','o1')})
    return cases, raw, counts


if __name__ == '__main__':
    require(sys.argv[1:] == ['freeze'], 'one-time freeze only')
    blob = freeze(*appointments())
    with (HERE/'Freeze.json').open('xb') as handle:
        handle.write(blob)
    print('Sealed before price comparisons', digest(blob))

