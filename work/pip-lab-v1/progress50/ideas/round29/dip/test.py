"""Audit clocks from pinned metadata only. Exercise directions on invented closes only."""
from calendar import monthrange
from collections import Counter
import csv
from datetime import datetime, UTC
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sys

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 12)
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
H = 3600
SYMS = 'BNB BTC ETH SOL TAO XRP ZEC'.split()


def epoch(text):
    d = datetime.fromisoformat(text)
    assert d.tzinfo == UTC
    return int(d.timestamp())


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime('%Y-%m-%dT%H:%MZ')


def endpoints(d):
    return d-169*H, d-H


def hours(d):
    old, last = endpoints(d)
    return range(old, last+H, H)


def invented(nominee, d, sample):
    if not nominee:
        return 'blank'
    assert nominee in SYMS
    n = 0
    for s in SYMS:
        if s == nominee:
            continue
        series = [sample.get((s, t)) for t in hours(d)]
        if any(v is None or not v.is_finite() or v <= 0 for v in series):
            return 'withhold'
        n += series[-1] > series[0]
    return 'retain' if n >= 4 else 'reject'


def challenge():
    sample = {}
    for i, s in enumerate(SYMS):
        for t in range(-169*H, 0, H):
            sample[s, t] = D(100)
        sample[s, -169*H] = D(100)
        sample[s, -168*H] = D(150)  # a 167-hour interval would reverse the result
        sample[s, -H] = D(101 if i <= 4 else 100)
        sample[s, 0] = D(90)
    latest = -H
    cases = [
        ('blank needs no peer prices', {}, '', 'blank'),
        ('four correct, ignoring current bar', sample, 'BNB', 'retain'),
        ('three plus nominee, ties excluded', {**sample, ('TAO', latest): D(100)}, 'BNB', 'reject'),
        ('tiny positive counts', {**sample, ('TAO', latest): D('100.00000001')}, 'BNB', 'retain'),
        ('omit nominee', {k:v for k,v in sample.items() if k[0] != 'BNB'}, 'BNB', 'retain'),
        ('missing older, no nearby substitute', {k:v for k,v in sample.items() if k != ('ZEC', -169*H)}, 'BNB', 'withhold'),
        ('missing latest despite four positives', {k:v for k,v in sample.items() if k != ('XRP', latest)}, 'BNB', 'withhold'),
        ('missing interior, both endpoints present', {k:v for k,v in sample.items() if k != ('ZEC', -80*H)}, 'BNB', 'withhold'),
        ('invalid interior', {**sample, ('ZEC', -2*H): D(-1)}, 'BNB', 'withhold'),
        ('zero', {**sample, ('ZEC', latest): D(0)}, 'BNB', 'withhold'),
        ('nonfinite', {**sample, ('ZEC', latest): D('NaN')}, 'BNB', 'withhold'),
    ]
    for name, sample, nominee, expected in cases:
        assert invented(nominee, 0, sample) == expected, name
    return [name for name, *_ in cases]


def read(name, expected):
    p = LAB/name
    assert p.resolve() == p and p.is_relative_to(LAB) and p.stat().st_size < 100000
    data = p.read_bytes()
    assert hashlib.sha256(data).hexdigest() == expected, name
    return data


pre = '4ad2d402666ec7efb760da7bdc6ce9f7cf2171ad24c77411bbcd3607d97d160b'
earlier = '8bb7ce93f1a3a9ba92cdd0c654639788245e2e28fbf3f2a5700fb7874a53386b'
pins = json.loads(read('progress50/ideas/round25/dip/Checks.json', pre))['sha256']
timing = json.loads(read('progress50/ideas/round27/dip/Timing.json', earlier))


def meta(name):
    return json.loads(read(name, pins[name]))


L, R, U = map(epoch, ['2025-08-01T00:00Z', '2026-08-01T00:00Z', '2026-12-01T00:00Z'])
assert epoch(timing['first_kucoin_received_utc']) > U
assert epoch(timing['binance_archive_check_utc']) > U
kc = meta('teams/quantity_hold/Coverage.json')
src = meta('teams/quantity_hold/Source.json')
bn = meta('inputs/majors.json')
ext = meta('later_archive/Manifest.json')
assert kc['archive'][0] == L-168*H and kc['archive'][1] >= U
assert bn['end'] == R and bn['start'] + bn['hours']*H == R
assert bn['symbols'] == [s+'USDT' for s in SYMS]
assert bn['sha'] == pins['inputs/majors.bin']
catalog = meta('progress50/transfer/Receipt.json')['extra_archive']
assert catalog['first'] == bn['start'] and catalog['end_exclusive'] == U
assert catalog['missing_bars'] == 0 and catalog['symbols'] == bn['symbols']
assert catalog['total_bars'] == 7*((U-bn['start'])//H)
assert ext['complete'] and len(ext['sources']) == 28
assert ext['hours'] == (U-R)//H*7
months = {(r['symbol'], r['month']): r for r in ext['sources']}
for s in SYMS:
    q = kc['series'][s]
    assert q['valid'] == q['rows'] == (kc['archive'][1]-kc['archive'][0])//H
    assert not q['invalid'] and not q['missing'] and src['missing'][s] == 0
    assert pins['venue_public/'+s+'.csv'] == src['sha256'][s]
    for month in range(8, 12):
        z = months[s+'USDT', f'2026-{month:02}']
        assert z['hours'] == z['bars'] == 24*monthrange(2026, month)[1]
        assert z['inactive'] == z['missing'] == 0
        assert pins['later_archive/'+z['file']] == z['sha256']

feeds = {'kucoin': kc['archive'][0], 'binance': bn['start']}
file = 'progress50/source/Picks.csv'
choices = meta('progress50/source/Choices.json')
assert choices['files']['Picks.csv'] == pins[file] == timing['picks_sha256']
rows = list(csv.DictReader(read(file, pins[file]).decode('ascii').splitlines(), strict=True))
for d, r in zip(range(L, U, 6*H), rows, strict=True):
    assert r['decision'] == iso(d)
    assert all(r[f] in ['', *SYMS] for f in feeds)


def audit(feed, window, start):
    selected = rows[(start-L)//(6*H):]
    assert len(selected) == timing['counts'][window]['reviews']
    assert not selected[0][feed]
    first_bound = start-168*H
    older_first = endpoints(start)[0]
    assert older_first == first_bound-H
    missing = 0
    positions = 0
    symbols = Counter()
    endpoints_used = set()
    examples = []
    transitions = 0
    for r in selected:
        sym = r[feed]
        if not sym:
            continue
        d = epoch(r['decision'])
        old, last = endpoints(d)
        stamps = hours(d)
        assert last-old == 168*H and len(stamps) == 169
        assert stamps[0] == old and stamps[-1] == last
        assert first_bound <= old <= last < d < d+H < U
        peers = [s for s in SYMS if s != sym]
        assert len(peers) == 6
        for peer in peers:
            # All seven series passed zero-gap archive checks above.
            positions += len(stamps)
            assert all(feeds[feed] <= t < U and t % H == 0 for t in stamps)
            for t in (old, last):
                if not feeds[feed] <= t < U:
                    missing += 1
                endpoints_used.add((peer, t))
        symbols[sym] += 1
        transitions += old < R <= last
        if not examples:
            examples.append(dict(symbol=sym, old=iso(old), last=iso(last), review=iso(d), entry=iso(d+H)))
    n = sum(symbols.values())
    assert n == choices['overlap'][window][feed] and missing == 0 and positions == n*6*169
    return dict(reviews=len(selected), blank=len(selected)-n, nominated=n, peer_comparisons=n*6,
                peer_hours_including_repeats=positions, missing_peer_hours=0,
                endpoints=n*12, distinct_peer_endpoint_hours=len(endpoints_used), missing_endpoints=missing,
                first_blank_old_hour=iso(older_first), in_full_archive=older_first >= feeds[feed],
                in_standalone_warmup=older_first >= first_bound, first_nomination=examples[0],
                nominated_across_august_2026_boundary=transitions, by_nominee=symbols)


print(json.dumps(dict(preflight_sha256=pre, timing_sha256=earlier, picks_sha256=pins[file],
                      invented=challenge(), metadata_only=True,
                      windows={w:{f:audit(f, w, start) for f in feeds}
                               for w,start in [('full', L), ('restart', R)]}), indent=2, sort_keys=True))
