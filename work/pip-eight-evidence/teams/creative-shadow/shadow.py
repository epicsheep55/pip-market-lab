"""Matched entry-date experiments on archived SOLUSDC bars. No live or network tools."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import datetime as dt
import hashlib
import io
import json
import math
from pathlib import Path
import random
from statistics import mean, median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'teams' / 'trend'))
import native as n
import trend as ch

SAMPLES, MAX_SCHEDULES, SEED = 2000, 50_000, 19
PULL = 'Trend pullback'
CHANNEL = 'Slow SOL channel'


def save(name, buf):
    dst = HERE / name
    n.ok(dst.resolve() == dst and dst.parent == HERE, 'unsafe output')
    if dst.exists():
        n.ok(dst.read_bytes() == buf, f'non-repeatable result {name}')
    else:
        with dst.open('xb') as stream:
            stream.write(buf)


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + '\n').encode('utf-8')


def sources():
    files = [HERE / k for k in ('Plan.md', 'shadow.py', 'test_shadow.py')]
    files += [ROOT / f for f in ('native-ab.json', 'native.py', 'spot.py', 'Native.md',
                                 'teams/trend/trend.py', 'teams/trend/ledger.json',
                                 'teams/trend/Protocol.md')]
    return {f.relative_to(ROOT).as_posix(): n.sha(f.read_bytes()) for f in files}


def stamp_bucket(t):
    d = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    return d.strftime('%Y-%m %H')


def buckets(q, lo, hi, channel, channel_sells, observed):
    """Enumerate availability from the last closed bar, never the future path."""
    counts = Counter(stamp_bucket(t) for t in observed)
    eligible = defaultdict(list)
    for t in range(lo, hi if channel else hi - n.T - n.S + 1, n.CH):
        key = stamp_bucket(t)
        if key not in counts or q[t - n.S][4] < 500:
            continue
        if channel and t + n.S in channel_sells:
            continue
        eligible[key].append(t)
    n.ok(len(observed) == len(set(observed)), 'duplicate observed decision')
    n.ok(all(t in eligible[stamp_bucket(t)] for t in observed), 'observed decision excluded')
    return {k: (counts[k], eligible[k]) for k in sorted(counts)}


def sample(populations, rng):
    proposed = [t for k, pool in populations.values() for t in rng.sample(pool, k)]
    return sorted(proposed)


def replay(q, lo, hi, signals, sells, channel, stress=False):
    fr = n.CASES['stress' if stress else 'primary']
    result = (ch.replay(q, lo, hi, (signals, sells), fr) if channel else
              n.path(q, signals, lo, hi, fr))
    n.ok(result['n'] + sum(result['skipped'].values()) == len(signals), 'unexplained schedule')
    after = lo - 1
    for tr in result['trades']:
        t, buy, sell = tr['signal'], tr['buy'], tr['sell']
        n.ok(after < t and t + n.S == buy and buy < sell <= hi, 'overlap or out of bounds')
        n.ok(t in signals, 'unknown entry')
        after = sell
    return result


def metric(controls, actual):
    """Fractions include ties. Order-statistic percentiles use nearest rank."""
    v = sorted(controls)
    m = len(v)
    n.ok(m > 0 and all(math.isfinite(x) for x in v), 'bad observations')
    ge = sum(x >= actual - 1e-12 for x in v)
    gt0 = sum(x > 0 for x in v)
    return dict(observed=actual, count_ge_observed=ge, share_ge_observed=ge / m,
                positive=gt0, positive_fraction=gt0 / m, mean=mean(v),
                p05=v[math.ceil(.05 * m) - 1], median=median(v), p95=v[math.ceil(.95 * m) - 1])


def report(rows, actual):
    return dict(schedules=len(rows),
                primary_count_distribution=dict(Counter(r['fills'] for r in rows)),
                stress_count_distribution=dict(Counter(r['stress_fills'] for r in rows)),
                mean_exposure_hours=mean(r['hours'] for r in rows),
                unique_schedules=len(set(r['dates'] for r in rows)),
                **{key: metric([r[key] for r in rows], actual[key]) for key in ('net', 'no_best', 'stress')})


def simulate(q, lo, hi, method, orig, sells, expected):
    channel = method == CHANNEL
    for cost in ('primary', 'stress'):
        got = replay(q, lo, hi, orig, sells, channel, stress=cost == 'stress')
        n.ok(got == expected[cost], f'baseline mismatch {method}/{cost}')
    primary = expected['primary']
    observed = [tr['signal'] for tr in primary['trades']]
    actual = dict(net=primary['net'], no_best=primary['no_best'], stress=expected['stress']['net'],
                  fills=len(observed), stress_fills=expected['stress']['n'],
                  hours=sum(tr['sell'] - tr['buy'] for tr in primary['trades']) / n.H)
    populations = buckets(q, lo, hi, channel, sells, observed)
    rng = random.Random(SEED)
    rows, skipped = [], Counter()
    success = 0
    all_hash = hashlib.sha256()
    for draw in range(1, MAX_SCHEDULES + 1):
        ticks = sample(populations, rng)
        candidate = replay(q, lo, hi, ticks, sells, channel)
        skipped.update(candidate['skipped'])
        all_hash.update(n.dump([draw, ticks, candidate['net'], candidate['n']]) + b'\n')
        match = candidate['n'] == len(observed)
        if match:
            success += 1
        if draw <= SAMPLES or match:
            stress = replay(q, lo, hi, ticks, sells, channel, stress=True)
            rows.append(dict(draw=draw, unrestricted=int(draw <= SAMPLES), matched=int(match),
                             dates=' '.join(map(str, ticks)), fills=candidate['n'], net=candidate['net'],
                             no_best=candidate['no_best'], stress_fills=stress['n'], stress=stress['net'],
                             hours=sum(tr['sell'] - tr['buy'] for tr in candidate['trades']) / n.H))
        if success == SAMPLES:
            break
    n.ok(len(rows) >= SAMPLES and success > 0, 'no comparable samples')
    unrestricted = [row for row in rows if row['unrestricted']]
    matched = [row for row in rows if row['matched']]
    n.ok(len(matched) == success, 'matched rows')
    csvbuf = io.StringIO(newline='')
    writer = csv.DictWriter(csvbuf, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    data = csvbuf.getvalue().encode('utf-8')
    filename = 'channel.csv' if channel else 'pullback.csv'
    save(filename, data)
    meta = {key: dict(wanted=k, available=len(pool)) for key, (k, pool) in populations.items()}
    return dict(name=method, actual=actual, strata=meta, attempts=draw, matched_count=success,
                shortfall=SAMPLES - success, rejected=draw - success, skipped_trades=dict(skipped),
                unrestricted=report(unrestricted, actual), matched=report(matched, actual),
                csv=filename, csv_sha256=n.sha(data), all_draws_sha256=all_hash.hexdigest())


def run():
    if sys.argv[1:] == ['--freeze']:
        save('freeze.json', encoded(dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(), hashes=sources())))
        return
    n.ok(sys.argv[1:] == [], 'unexpected arguments')
    n.ok(json.loads((HERE / 'freeze.json').read_bytes())['hashes'] == sources(), 'frozen inputs changed')
    q = n.tape('ab')
    lo, hi = n.bounds('ab')
    base = n.read('native-ab.json')
    n.ok(base['begin'] == lo and base['end'] == hi and base['names'][0] == PULL, 'unexpected base')
    n.ok(ch.source_hashes() == json.loads(ch.FREEZE.read_bytes())['hashes'], 'upstream channel freeze changed')
    signals = n.candidates(q, lo, hi)[0]
    entered, sells = ch.signals(q, lo, hi)
    channel = n.read('teams/trend/ledger.json')['ab']
    n.ok(channel['lo'] == lo and channel['hi'] == hi, 'channel dates')
    results = {}
    for method, entries, cal, expected in ((PULL, signals, set(), base['trials'][0]),
                                            (CHANNEL, entered, sells, channel)):
        result = simulate(q, lo, hi, method, entries, cal, expected)
        results[method] = result
        print(method, result['attempts'], result['matched_count'], result['actual']['net'],
              result['matched']['net']['share_ge_observed'], result['unrestricted']['net']['share_ge_observed'],
              flush=True)
    report_data = dict(seed=SEED, samples=SAMPLES, maximum_attempts=MAX_SCHEDULES, start=n.iso(lo),
                       exclusive_end=n.iso(hi), exploratory=True, strategies=results,
                       plan_sha256=n.sha((HERE / 'freeze.json').read_bytes()))
    save('summary.json', encoded(report_data))


if __name__ == '__main__':
    run()
