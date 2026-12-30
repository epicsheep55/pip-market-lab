"""Calendar-only check: no price, return, account or fill inputs."""
from collections import Counter
from datetime import datetime, UTC
from hashlib import sha256
from pathlib import Path
import csv
import json
import sys

assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert __debug__ and sys.version_info[:2] == (3, 12)
P = Path(__file__).resolve().parents[3]
PINS = {
    'source/Picks.csv':'25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993',
    'source/Choices.json':'ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c',
    'source/Plan.md':'c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420',
    'ideas/round37/dip/Timing.json':'0012899300c2325c80e62299193e094e797eb962d25dd10d90aba53e094c7d41',
}
FEEDS = ('kucoin','binance')
SYMS = ('','BNB','BTC','ETH','SOL','TAO','XRP','ZEC')


def read(name):
    path = P/name
    assert path.resolve() == path and path.is_relative_to(P) and path.stat().st_size < 100000
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == PINS[name]
    return raw


def iso(hour):
    return datetime.fromtimestamp(hour*3600, UTC).strftime('%Y-%m-%dT%H:%MZ')


def utc(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())//3600


def validate(rows, start, end):
    for d, row in zip(range(start,end,6), rows, strict=True):
        if len(row) != 3 or row[0] != iso(d) or any(s not in SYMS for s in row[1:]):
            raise ValueError('irregular calendar or invalid nomination')
        yield d, row[1], row[2]


def appointments(series, start, end):
    return [(t,s) for t,s in series if start <= t < end and s and t+25 < end]


def overlap(points):
    lags = Counter()
    same = both = touch = shared_hours = 0
    for (t,s), (d,r) in zip(points, points[1:]):
        lag = d-t
        assert lag > 0 and lag%6 == 0
        lags[str(lag) if lag <= 24 else 'over_24'] += 1
        # Confirm interval arithmetic against intersection of exact holding-hour labels.
        shared = len(set(range(t+1,t+25)).intersection(range(d+1,d+25)))
        assert shared == max(24-lag, 0)
        shared_hours += shared
        same += shared > 0 and s == r
        both += shared > 0
        touch += lag == 24
    return dict(nonblank=len(points), adjacent=max(0,len(points)-1), overlap=both,
                overlapping_same_symbol=same, overlapping_different_symbol=both-same,
                touching_only=touch, lag_hours=dict(lags),
                sum_pairwise_shared_hours=shared_hours)


def synthetic():
    checks = []
    def expect(label, ok):
        assert ok, label
        checks.append(label)
    for gap in (6,12,18,24,30):
        info = overlap([(0,'BTC'), (gap,'ETH')])
        expect(f'{gap}h gap', info['sum_pairwise_shared_hours'] == max(0,24-gap)
               and info['overlap'] == int(gap < 24) and info['touching_only'] == int(gap == 24))
    short = [(-6,'ETH'), (0,'BTC'), (6,''), (12,'BTC'), (18,'SOL')]
    result = appointments(short, 0, 43)
    expect('blank preserves clocks, prestart and equality at end excluded', result == [(0,'BTC'), (12,'BTC')])
    expect('repeated ticker overlaps across blank', overlap(result)['overlapping_same_symbol'] == 1)
    expect('one more hour permits expiry', appointments(short, 0, 44)[-1] == (18,'SOL'))
    expect('restart removes predecessor', overlap(appointments(short,12,43))['adjacent'] == 0)
    expect('no adjacent pair on empty schedule', overlap([])['adjacent'] == 0)
    for name, stamps in [('missing', [0]), ('duplicate', [0,0]), ('shifted', [0,7])]:
        try:
            list(validate([(iso(t),'','') for t in stamps],0,12))
        except ValueError:
            checks.append(name+' clock rejected')
        else:
            raise AssertionError(name)
    return checks


def run():
    read('source/Plan.md')
    receipt = json.loads(read('source/Choices.json'))
    assert receipt['files']['Picks.csv'] == PINS['source/Picks.csv']
    old = json.loads(read('ideas/round37/dip/Timing.json'))['windows']
    L,R,U = map(utc, ('2025-08-01','2026-08-01','2026-12-01'))
    rows = csv.reader(read('source/Picks.csv').decode('ascii').splitlines(), strict=True)
    assert next(rows) == ['decision', *FEEDS]
    grid = list(validate(rows,L,U))
    windows = {}
    for window, start in [('full',L), ('restart',R)]:
        times = range(start,U,6)
        meta = old[window]
        assert len(times) == receipt['overlap'][window]['dates'] == meta['reviews']
        assert iso(start-168) == meta['first_label'] and iso(start-1) == meta['newest_label']
        allowed = [d for d in times if d+25 < U]
        late = [iso(d) for d in times if d+25 >= U]
        assert late == meta['too_late_even_if_nominated'] and len(late) == 4
        assert all(not a and not b for d,a,b in grid if d+25 >= U)
        assert all(start-168 <= d-1 < d < d+1 < d+25 < U for d in allowed)
        assert iso(allowed[-1]) == meta['last_possible_review']
        by_feed = {}
        for col, feed in enumerate(FEEDS, 1):
            points = appointments([(r[0],r[col]) for r in grid],start,U)
            assert len(points) == receipt['overlap'][window][feed]
            assert all(t in times and t+25 < U for t,_ in points)
            by_feed[feed] = overlap(points)
        windows[window] = dict(reviews=len(times), calendar_only_eligible=len(allowed),
             start=iso(start), first_prior_open_label=iso(start-1), first_possible_open=iso(start+1),
             last_review_that_fits=iso(allowed[-1]), last_entry=iso(allowed[-1]+1),
             last_expiry=iso(allowed[-1]+25), late_blank_utc=late, feeds=by_feed)
    return dict(sha256=PINS, synthetic=synthetic(), windows=windows)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True))
