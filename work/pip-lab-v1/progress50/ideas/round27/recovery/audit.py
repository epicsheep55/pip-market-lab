"""Inventory prior quotes only. No market bars, pricing routines or new account replay."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime as dt, timedelta
from decimal import Decimal as D
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
        and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Requires Python 3.12 -B -I -S")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
F = ROOT / 'source'
W = ROOT / 'ideas/round25'
H = timedelta(hours=1)
END = dt.fromisoformat('2026-12-01T00:00Z')
CAP = D('.62')
FEEDS = ('kucoin', 'binance')
ORDER = ('daily', 'crossed', 'round25', 'unextended')


def checked(path, pin):
    b = path.read_bytes()
    assert hashlib.sha256(b).hexdigest() == pin, path
    return b


def read(path, pin):
    return json.loads(checked(path, pin))


def rows(path, pin):
    return csv.DictReader(io.StringIO(checked(path, pin).decode('utf-8-sig')))


def inspect():
    one = read(F/'Agreement.json', 'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3')
    two = read(W/'Agreement.json', '06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9')
    old = read(F/'Receipt.json', one['primary'])
    new = read(W/'retest/Receipt.json', two['primary'])
    assert new['files'] == two['files']
    inputs = read(F/'Cost-inputs.json', old['inputs'])
    choices = read(F/'Choices.json', inputs['source/Choices.json'])
    for name in ('continuation/day.py', 'source/costs.py'):
        checked(ROOT/name, inputs[name])
    picks = {}
    for r in rows(F/'Picks.csv', choices['files']['Picks.csv']):
        assert r['decision'] not in picks
        picks[r['decision']] = r
    assert len(picks) == one['elections'] == 1948
    shared = {t: r['kucoin'] for t, r in picks.items() if r['kucoin'] and r['kucoin'] == r['binance']}
    history = defaultdict(dict)
    counts = Counter()
    excluded = Counter()
    for folder, pin in ((F, old['files']), (W, new['files'])):
        def records(name):
            for r in rows(folder/name, pin[name]):
                feed = r.get('execution', r.get('feed'))
                key = r['window'], feed, int(r['micro']), r.get('signal', feed), r.get('mode', 'round25')
                yield key, r
        sold = {}
        for key, r in records('Sales.csv'):
            sale_key = key, r['decision']
            assert sale_key not in sold
            sold[sale_key] = r
        latest = {}
        funds = defaultdict(lambda: D(8))
        exit_time = {}
        for key, r in records('Reviews.csv'):
            _, feed, fee, signal, mode = key
            stamp, symbol, status = r['decision'], r['symbol'], r['status']
            instant = dt.fromisoformat(stamp)
            assert feed in FEEDS and fee in (0, 200) and picks[stamp][signal] == symbol
            assert key not in latest or instant == latest[key] + 6*H
            latest[key] = instant
            assert ((key, stamp) in sold) == (status == 'bought')
            if status not in ('bought', 'close', 'open'):
                continue
            assert key not in exit_time or exit_time[key] < instant
            cap = min(CAP, funds[key]/10)
            assert instant + 25*H < END and cap == CAP
            assert symbol
            group = ('unextended' if mode == 'continuation' else 'round25' if folder == W else
                     'daily' if signal == feed else 'crossed')
            payload = None
            if status == 'bought':
                s = sold.pop((key, stamp))
                if mode == 'daily':
                    excluded[key] += shared.get(stamp) != symbol
                assert s['symbol'] == symbol and D(s['cap']) == cap
                funds[key] = D(s['settled'])
                start = dt.fromisoformat(s['entry'])
                end = exit_time[key] = dt.fromisoformat(s['exit'])
                assert start == instant + H
                if int(s.get('extended', 0)):
                    assert mode == 'continuation'
                    counts['extended'] += 1
                    continue
                assert start <= end <= start + 24*H < END
                assert s['reason'] == ('time' if end == start + 24*H else 'stop')
                payload = (s['entry'], s['exit'], s['reason'],
                           *(D(s[f]) for f in ('units', 'buy', 'sell', 'debit', 'credit', 'net', 'gross')))
            lot = (feed, fee, stamp, symbol, cap)
            counts['seen'] += 1
            if shared.get(stamp) == symbol:
                counts['shared_seen'] += 1
            data = status, payload
            assert all(v == data for v in history[lot].values()), ('conflicting lot', lot)
            history[lot][group] = data
        assert not sold
        for key, r in records('Accounts.csv'):
            assert D(r['cash']) == funds[key] and int(r['missing']) == int(r['unresolved']) == 0
    assert len(excluded) == 16
    for (window, _, _, signal, _), n in excluded.items():
        assert n == {('full', 'kucoin'): 12, ('full', 'binance'): 14,
                     ('restart', 'kucoin'): 4, ('restart', 'binance'): 5}[window, signal]
    return shared, history, counts


def coverage(shared, history, counts):
    shared = {t: s for t, s in shared.items() if dt.fromisoformat(t) + 25*H < END}
    gaps, aggregate = [], []
    print('prior rows', dict(counts), 'distinct prior keys', len(history), 'shared stamps', len(shared),
          file=sys.stderr)
    for window in ('full', 'restart'):
        for feed in FEEDS:
            for fee in (0, 200):
                c = Counter()
                for t, s in shared.items():
                    if window == 'restart' and t < '2026-08-01T00:00Z':
                        continue
                    lot = feed, fee, t, s, CAP
                    c['possible'] += 1
                    if lot not in history:
                        if window == 'full':
                            gaps.append(lot)
                        c['uncovered'] += 1
                        continue
                    group = next(k for k in ORDER if k in history[lot])
                    status, _ = history[lot][group]
                    c[status] += 1
                    c[group] += 1
                assert c['possible'] == sum(c[g] for g in ORDER) + c['uncovered']
                assert c['possible'] == sum(c[g] for g in ('bought', 'close', 'open', 'uncovered'))
                fields = ('possible', 'bought', 'close', 'open', 'uncovered', *ORDER)
                aggregate.append(dict(window=window, feed=feed, micro=fee, **{g: c[g] for g in fields}))
    return aggregate, gaps


if __name__ == '__main__':
    summary, uncovered = coverage(*inspect())
    if sys.argv[1:] == ['--gaps']:
        for lot in uncovered:
            print(*lot, sep=',')
    else:
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, list(summary[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(summary)
        payload = stream.getvalue().encode('ascii')
        print(stream.getvalue())
        target = HERE/'Coverage.csv'
        if sys.argv[1:] == ['--save'] and not target.exists():
            with target.open('xb') as f:
                f.write(payload)
        if target.exists():
            assert target.read_bytes() == payload
