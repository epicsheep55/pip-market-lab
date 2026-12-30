"""Read the PIP-337 calendar and status timestamps only. Never evaluate historical gains."""
from collections import Counter
import csv
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 12)
P = Path(__file__).resolve().parents[3]
HOME = P/'robustness/round29'
H = 3600


def read(path, expected):
    assert path.resolve() == path and path.is_relative_to(P.parent) and path.stat().st_size < 500000
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == expected, path.name
    return raw


def epoch(text):
    point = datetime.fromisoformat(text)
    assert point.tzinfo == UTC and point.strftime('%Y-%m-%dT%H:%MZ') == text
    assert point.minute == 0
    return int(point.timestamp())


def check():
    pin = '9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42'
    cert = json.loads(read(HOME/'Prices.json', pin))
    assert cert['cap'] == '0.62' and cert['missing'] == cert['unresolved'] == 0
    read(HOME/'Scope.md', cert['scope'])
    read(HOME/'opportunities.py', cert['program'])
    for name in ['source/Choices.json', 'source/Cost-inputs.json', 'ideas/round27/retest/daycache.py']:
        read(P/name, cert['inputs'][name])
    costs = json.loads((P/'source/Cost-inputs.json').read_bytes())
    read(P/'continuation/day.py', costs['continuation/day.py'])
    read(P.parent/'teams/quantity_hold/replay.py',
         '361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4')
    choices = json.loads((P/'source/Choices.json').read_bytes())
    picks = read(P/'source/Picks.csv', choices['files']['Picks.csv'])
    L, R, U = map(epoch, ('2025-08-01T00:00Z', '2026-08-01T00:00Z', '2026-12-01T00:00Z'))
    expected = set()
    late = []
    feeds = ('kucoin', 'binance')
    for t, row in zip(range(L, U, 6*H), csv.DictReader(picks.decode('ascii').splitlines()), strict=True):
        assert epoch(row['decision']) == t
        if t + 25*H >= U:
            late.append(row['decision'])
            assert not any(row[f] for f in feeds)
            continue
        for feed in feeds:
            if row[feed]:
                expected.add((feed, t, row[feed]))
    assert len(late) == 4

    # Whitelist timing columns. Do not consume amounts, origin or any hindsight selection.
    raw = read(HOME/'Opportunities.csv', cert['table'])
    reader = csv.reader(raw.decode('ascii').splitlines(), strict=True)
    header = next(reader)
    fields = [header.index(k) for k in 'feed micro decision symbol status entry exit reason'.split()]
    seen = set()
    stops_on_review = set()
    timing = Counter()
    for row in reader:
        assert len(row) == len(header)
        feed, m, stamp, sym, status, entry, end, reason = (row[i] for i in fields)
        t = epoch(stamp)
        key = feed, t, sym
        assert key in expected and m in ('0', '200') and (key, m) not in seen
        seen.add((key, m))
        timing[status] += 1
        if status in ('close', 'open'):
            assert not (entry or end or reason)
            continue
        assert status == 'ok' and epoch(entry) == t+H
        sale = epoch(end)
        assert t+H <= sale <= t+25*H < U
        assert reason == ('time' if sale == t+25*H else 'stop')
        if sale % (6*H) == 0:
            assert reason == 'stop'
            stops_on_review.add(key)
    assert timing == cert['statuses']
    assert len(seen) == 2*len(expected) == cert['size']
    assert all((k, arm) in seen for k in expected for arm in ('0', '200'))
    return dict(prices_sha256=pin, table_sha256=cert['table'], picks_sha256=choices['files']['Picks.csv'],
                aligned_time_rows=len(seen), absent_required_rows=0, tail_blank_reviews_utc=late,
                appointments_with_stop_at_review_hour=len(stops_on_review),
                full_review_count=(U-L)//(6*H), restart_review_count=(U-R)//(6*H))


if __name__ == '__main__':
    print(json.dumps(check(), indent=2, sort_keys=True))
