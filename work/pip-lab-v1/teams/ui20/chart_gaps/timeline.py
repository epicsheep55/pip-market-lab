"""Compare every embedded timestamp and chart balance with the public offline inputs."""
import csv
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
preview = sys.argv[1] if len(sys.argv) > 1 else 'View-2dce4bc7731c.html'
if not re.fullmatch(r'View-[a-f0-9]+\.html', preview):
    raise ValueError('expected saved preview')
page = (LAB / 'results_room' / preview).read_bytes()
books = json.loads(next(s[12:].rstrip(';') for s in page.decode().splitlines() if s.startswith('const books=')))
hashes = json.loads((HERE / 'Recount.json').read_bytes())['inputs']
continuous = 'teams/replication20/common_clock/'
receipt = json.loads((LAB / continuous / 'Receipt.json').read_bytes())
for name in ('Daily.csv', 'Trades.csv'):
    hashes[continuous + name] = receipt['files'][name]


def get(name):
    data = (LAB / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != hashes[name]:
        raise ValueError('input changed ' + name)
    if name.endswith('.csv'):
        return list(csv.DictReader(data.decode('utf-8-sig').splitlines()))
    return json.loads(data)


def stamp(t):
    return int(datetime.fromisoformat(t).replace(tzinfo=UTC).timestamp())


def check(got, expected, label):
    if got != expected:
        raise ValueError(label)


def verify():
    count = {}
    daily = {'whole': get(continuous + 'Daily.csv'), 'annual': get('teams/vibe_cross/Daily.csv')}
    trades = {'whole': get(continuous + 'Trades.csv'), 'annual': get('teams/vibe_cross/Trades.csv')}
    breezy = get('teams/breezy_check/Sales.csv')
    periods = get('teams/breezy_check/Results.json')['paths']
    j = get('jev_replay/Recorded.json')
    results = get('jev_replay/Results.json')['periods']
    bees = get('teams/beebots/beebots-30-days-hourly.csv')
    for key, views in books.items():
        for mode, settings in views.items():
            for fee, stored in settings.items():
                label = '/'.join((key, mode, fee))
                if key == 'vibe':
                    group = 'whole' if mode == 'whole' else 'annual'
                    def keep(r):
                        return r['case'] == fee and (mode == 'whole' or r['year'] == mode)
                    selected = list(filter(keep, daily[group]))
                    expected = {r['date']: int(r['equity']) for r in selected if r['rule'] == 'sma'}
                    hold = {r['date']: int(r['equity']) for r in selected if r['rule'] == 'hold'}
                    ys = [[stamp(day), value, hold[day]] for day, value in expected.items()]
                    exits = [[stamp(r['entry_date']), stamp(r['exit_date'])] for r in trades[group]
                             if keep(r) and r['rule'] == 'sma']
                    check([r[1:3] for r in stored['rows']], exits, label + ' sale dates')
                elif key == 'breezy':
                    def keep(r):
                        return r['window'] == mode and r['case'] == fee
                    sales = list(filter(keep, breezy))
                    ys = [[next(filter(keep, periods))['left_utc'], 8000000]]
                    ys.extend([[int(r['sale']), int(r['cash'])] for r in sales])
                    check([r[1:3] for r in stored['rows']], [[int(r['entry']), int(r['sale'])] for r in sales],
                          label + ' sale timestamps')
                elif key == 'jev':
                    half = int(mode == 'late')
                    sales = j[half][fee]
                    ys = [[stamp('2025-04-01' if half else '2024-01-01'), 8000000]]
                    ys.extend([[r['t'] + 1200, r['after']] for r in sales])
                    check([r[1:3] for r in stored['rows']], [[r['t'] + 300, r['t'] + 1200] for r in sales],
                          label + ' price proxy timing')
                    outcome = results[half]['accounts'][fee]
                    check([stored['stop'], stored['status']], [outcome['blocked_on'], outcome['status']], label + ' stop')
                elif key == 'bees':
                    ys = [[stamp(r['hour_utc']), int(Decimal(r[mode + '_usd']) * 1000000)] for r in bees]
                    check(stored['gaps'], [[a[0], b[0]] for a, b in zip(ys, ys[1:]) if b[0] - a[0] > 3600],
                          label + ' missing marks')
                else:
                    raise ValueError(key)
                check(stored['ys'], ys, label + ' vertices')
                check(stored['last'], ys[-1][1], label + ' endpoint')
                count[label] = len(ys)
    check(len(count), 24, 'number of series')
    return dict(preview=preview, sha256=hashlib.sha256(page).hexdigest(), points=count, total=sum(count.values()))


if __name__ == '__main__':
    summary = verify()
    dest = HERE / preview.replace('.html', '-Timeline.json')
    data = (json.dumps(summary, sort_keys=True, indent=2) + '\n').encode()
    if not dest.exists():
        with dest.open('xb') as file:
            file.write(data)
    check(dest.read_bytes(), data, 'changed preview result')
    print('All', summary['total'], 'timestamps and balances matched across', len(summary['points']), 'states')
