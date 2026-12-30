"""Intersect price exposures twice using UTC half-open intervals and independent minute masks."""
import csv
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
HASHES = json.loads((HERE / 'Recount.json').read_bytes())['inputs']


def source(path):
    data = (LAB / path).read_bytes()
    if hashlib.sha256(data).hexdigest() != HASHES[path]:
        raise ValueError('changed ' + path)
    if path.endswith('.csv'):
        return list(csv.DictReader(data.decode('ascii').splitlines()))
    return json.loads(data)


def midnight(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=UTC).timestamp())


def stamp(t):
    return datetime.fromtimestamp(t, UTC).strftime('%Y-%m-%dT%H:%MZ')


def overlap(a, b):
    return max(a[0], b[0]) < min(a[1], b[1])


def run():
    data = source('teams/breezy_check/Sales.csv')
    trend = [(int(x['entry']), int(x['sale'])) for x in data
             if x['case'] == 'standard' and x['window'] == 'full' and x['symbol'] == 'BTC']
    data = source('teams/vibe_cross/Trades.csv')
    sma = [(midnight(x['entry_date']) + 86400, midnight(x['exit_date'])) for x in data
           if x['case'] == 'standard' and x['rule'] == 'sma']
    shared = [(max(a, c), min(b, d)) for a, b in trend for c, d in sma if max(a, c) < min(b, d)]
    if len(trend) != 56 or len(sma) != 12 or len(shared) != 29:
        raise ValueError('BTC exposure intervals')
    result = dict(standard_full_breezy_btc=len(trend), standard_sma_interior=len(sma),
                  positive_pair_intersections=len(shared), halves={},
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    phases = source('jev_replay/Recorded.json')
    for phase, rows in zip(['early', 'late'], phases, strict=True):
        holds = [(x['t'] + 300, x['t'] + 1200) for x in rows['standard'] if x['symbol'] == 'BTC']
        hits = [h for h in holds if any(overlap(h, pair) for pair in shared)]
        # Check every minute of every proxy hold against the two original interval lists.
        if any(a % 60 or b % 60 for a, b in trend + sma + holds):
            raise ValueError('minute method requires exact minute boundaries')
        minutes = {m for start, end in holds for m in range(start, end, 60)}
        active = [{m for m in minutes if any(a <= m < b for a, b in spans)} for spans in (trend, sma)]
        common = active[0] & active[1]
        mask = [h for h in holds if common.intersection(range(h[0], h[1], 60))]
        if mask != hits or len(common) != 15 * len(hits):
            raise ValueError('partial or inconsistent BTC overlap')
        result['halves'][phase] = dict(
            priced_jev_btc=len(holds), overlaps_trend=sum(any(overlap(h, b) for b in trend) for h in holds),
            overlaps_sma=sum(any(overlap(h, s) for s in sma) for h in holds), both=len(hits),
            shared_minutes=len(common), proxy_buys_utc=[stamp(h[0]) for h in hits])
    return result


if __name__ == '__main__':
    data = (json.dumps(run(), sort_keys=True, indent=2) + '\n').encode('ascii')
    dest = HERE / 'Overlap.json'
    if not dest.exists():
        with dest.open('xb') as file:
            file.write(data)
    if data != dest.read_bytes():
        raise ValueError('different overlap result')
    print(data.decode('ascii'))
