"""Audit saved review clocks and collection metadata only. No price or account reads."""
import calendar
from collections import Counter
import csv
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys

assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 12) and __debug__
folder = Path(__file__).resolve().parent
progress = folder.parents[2]
lab = progress.parent
syms = 'BNB BTC ETH SOL TAO XRP ZEC'.split()
H = 3600


def epoch(stamp):
    d = datetime.fromisoformat(stamp)
    assert d.tzinfo == UTC
    return int(d.timestamp())


def iso(stamp):
    return datetime.fromtimestamp(stamp, UTC).strftime('%Y-%m-%dT%H:%MZ')


def iso_ms(ms):
    return datetime.fromtimestamp(ms/1000, UTC).isoformat(timespec='milliseconds')


def checked(path, pin):
    assert path.resolve() == path and path.is_relative_to(lab) and path.stat().st_size < 400000
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pin, path.name
    return raw


pre_pin = '4ad2d402666ec7efb760da7bdc6ce9f7cf2171ad24c77411bbcd3607d97d160b'
prior = json.loads(checked(progress/'ideas/round25/dip/Checks.json', pre_pin))
pins = prior['sha256']
L, R, U = map(epoch, ('2025-08-01T00:00Z', '2026-08-01T00:00Z', '2026-12-01T00:00Z'))


def pinned(name):
    return checked(lab/name, pins[name])


def table(raw):
    return csv.DictReader(raw.decode('ascii').splitlines(), strict=True)


# Confirm the inspected clock implementations are the ones in the prior preflight.
for file in ['progress50/nominate.py', 'progress50/source/pick.py',
             'progress50/continuation/day.py', 'progress50/source/costs.py',
             'progress50/transfer/history.py', 'teams/net_hold/data.py',
             'teams/quantity_hold/replay.py']:
    pinned(file)

selections = json.loads(pinned('progress50/source/Choices.json'))
ku_meta = json.loads(pinned('progress50/support/Choices.json'))
ku_votes = table(checked(progress/'support/Choices.csv', ku_meta['lists']))
ku = [r for r in ku_votes if r['period'] == 'later' and epoch(r['decision_utc']) < U]
bn = table(pinned('progress50/source/Options.csv'))
votes = table(pinned('progress50/source/Picks.csv'))
assert votes.fieldnames == ['decision', 'kucoin', 'binance']
for name, digest in selections['files'].items():
    assert pins['progress50/source/'+name] == digest

# Intervals are half-open and labeled by bar opening time. No claim of live receipt.
manifest = json.loads(pinned('venue_public/Manifest.json'))
assert len(manifest['records']) == 63
ku_hours = {}
received = []
for symbol in syms:
    cursor = L - 168*H
    for i in range(9):
        k = f'{symbol}-{i}.json'
        row = json.loads(checked(lab/'venue_public/records'/k, manifest['records'][k]))
        assert row['symbol'] == symbol and row['page'] == i and row['state'] == 'ok'
        assert row['status'] == 200 and row['stop'] == cursor + row['rows']*H
        assert row['start'] == cursor and row['received'] >= row['sent'] > U*1000
        received.append(row['received'])
        for t in range(cursor, row['stop'], H):
            ku_hours[t] = max(ku_hours.get(t, 0), row['received'])
        cursor = row['stop']
    assert cursor >= U

old = json.loads(pinned('inputs/majors.json'))
new = json.loads(pinned('later_archive/Manifest.json'))
assert old['start'] <= L-168*H and old['end'] == R
assert old['symbols'] == [s+'USDT' for s in syms]
assert new['complete'] and epoch(new['start']) > U and len(new['sources']) == 28
months = {(r['symbol'], r['month']): r for r in new['sources']}
for s in syms:
    for m in range(8, 12):
        meta = months[s+'USDT', f'2026-{m:02}']
        assert meta['hours'] == meta['bars'] == 24*calendar.monthrange(2026, m)[1]
        assert meta['missing'] == meta['inactive'] == 0

index = []
windows = {'full': L, 'restart': R}
clock = {name: Counter() for name in windows}
classes = {name: Counter() for name in windows}
by_symbol = {name: Counter() for name in windows}
for line, (d, record, prior_ku, prior_bn) in enumerate(
        zip(range(L, U, 6*H), votes, ku, bn, strict=True), 2):
    stamp = iso(d)
    assert record['decision'] == prior_ku['decision_utc'] == prior_bn['decision'] == stamp
    assert epoch(stamp) == d and d % (6*H) == 0
    a, b = record['kucoin'], record['binance']
    assert a == prior_ku['plurality'] and a in ['', *syms] and b in ['', *syms]
    start, last, entry = d-168*H, d-H, d+H
    hist = range(start, d, H)
    assert len(hist) == 168 and hist[-1] == last and last+H == d < entry
    assert all(t in ku_hours and old['start'] <= t < U for t in hist)
    assert entry in ku_hours and entry < U
    assert ku_hours[last] > entry*1000
    tag = ('both_blank' if not a and not b else 'same' if a == b else
           'conflict' if a and b else 'only_kucoin' if a else 'only_binance')
    fits = entry + 24*H < U
    for name, left in windows.items():
        if d < left:
            continue
        assert start >= left-168*H
        classes[name][tag] += 1
        stats = clock[name]
        stats['reviews'] += 1
        stats['complete_prior_windows'] += 1
        stats['entry_and_day_fit'] += fits
        stats['outside_day_horizon'] += not fits
        stats['same_nonblank'] += tag == 'same'
        stats['same_nonblank_and_day_fits'] += tag == 'same' and fits
        stats['same_nonblank_missing_joint_receipt'] += tag == 'same' and ku_hours[last] > entry*1000
        stats['same_nonblank_with_joint_receipt'] += tag == 'same' and ku_hours[last] <= entry*1000
        if tag == 'same':
            by_symbol[name][a] += 1
    if tag == 'same':
        index.append(dict(source_line=line, ticker=a, first_open_utc=iso(start),
                          last_open_utc=iso(last), decision_utc=stamp, planned_entry_utc=iso(entry),
                          restart=d >= R, day_fits=fits))

for name, left in windows.items():
    assert classes[name] == selections['overlap'][name]['events']
    assert clock[name]['reviews'] == prior['windows'][name]['reviews']
    assert clock[name]['reviews'] == (U-left)//(6*H)
    clock[name]['days'] = (U-left)//(24*H)
    assert clock[name]['same_nonblank'] == sum(by_symbol[name].values())
assert len(index) == clock['full']['same_nonblank']

summary = dict(prior_sha256=pre_pin, picks_sha256=pins['progress50/source/Picks.csv'],
               pages=len(received), first_kucoin_received_utc=iso_ms(min(received)),
               last_kucoin_received_utc=iso_ms(max(received)), binance_archive_check_utc=new['start'],
               classes=classes, counts=clock, symbols=by_symbol,
               first=index[0], last=index[-1], first_restart=next(d for d in index if d['restart']))
if sys.argv[1:] == ['index']:
    writer = csv.DictWriter(sys.stdout, fieldnames=index[0], lineterminator='\n')
    writer.writeheader()
    writer.writerows(index)
else:
    assert not sys.argv[1:]
    print(json.dumps(summary, indent=2, sort_keys=True))
