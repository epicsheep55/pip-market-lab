"""PIP-289 independent replay. Python 3.12, -B -I -S. No outside packages."""
import csv
import hashlib
import io
import json
import math
import runpy
import statistics
import sys
from collections import deque
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PLAN = LAB / 'forecast/Plan.md'
DATA = LAB / 'multi_asset/Adjusted.csv'
SEAL = HERE / 'Precommit.json'
HASHES = {
    PLAN: '64203be10dfa5ffe42217e84019a139c7ac884ba369d5a2ca8b6eaaec134a923',
    DATA: '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
}
NAMES = ('Plain', 'Local', 'Trend', 'Reverse', 'Equal', 'Panel', 'Flat')
PAIRS = ('QQQ-SPY', 'GLD-SPY', 'XLE-SPY', 'NVDA-GOOGL')
THRESHOLDS = (-2, -1, 0, 1, 2)
QUARTERS = (0.25,) * 4
HEADINGS = 'k,pair,method,open,end,mask,p0,p1,p2,p3,p4,w0,w1,w2,w3,loss,center'.split(',')
mean = statistics.fmean


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def serialized(obj):
    return (json.dumps(obj, indent=2, allow_nan=False) + '\n').encode('utf-8')


def fingerprint():
    files = (PLAN, DATA, HERE / 'Precommit.md', Path(__file__).resolve(), HERE / 'synthetic.py')
    hashes = {f.name: digest(f.read_bytes()) for f in files}
    for file, value in HASHES.items():
        require(hashes[file.name] == value, 'input changed ' + file.name)
    return hashes


def read_sheet(raw):
    rows = csv.reader(io.StringIO(raw.decode('utf-8-sig')))
    header = next(rows)
    symbols = {s for pair in PAIRS for s in pair.split('-')}
    require(len(header) == len(set(header)) and header[0] == 'Date'
            and symbols.issubset(header), 'bad header')
    dates, boundaries = [], []
    for index, row in enumerate(rows):
        require(len(row) == len(header), 'missing column')
        day = date.fromisoformat(row[0])
        require(not dates or day > dates[-1], 'duplicate or reversed date')
        dates.append(day)
        # Validate discarded days and names too. Do not echo malformed values.
        try:
            prices = [Fraction(v) for v in row[1:]]
            positive = all(val > 0 and math.isfinite(float(val)) for val in prices)
        except (ValueError, OverflowError, ZeroDivisionError):
            raise ValueError('invalid price') from None
        require(positive, 'nonpositive price')
        if index % 10 == 0:
            boundaries.append({s: v for s, v in zip(header[1:], prices) if s in symbols})
    require(len(dates) == 2902 and len(boundaries) == 291, 'length')
    require(dates[0].isoformat() == '2014-12-31' and
            dates[-1].isoformat() == '2026-07-17', 'coverage')
    return dates, boundaries


def spread(origin, terminal, pair):
    left, right = pair.split('-')
    return 100 * (terminal[left] / origin[left] - terminal[right] / origin[right])


def mask(y):
    return ''.join('1' if y > t else '0' for t in THRESHOLDS)


def rms(sample):
    return max(0.05, math.sqrt(mean(x * x for x in sample)))


def tail(location, width):
    return tuple(min(0.99, max(0.01, 0.5 * math.erfc((t - location) / (width * math.sqrt(2)))))
                 for t in THRESHOLDS)


def weights(losses):
    recent = tuple(losses)[-26:]
    if not recent:
        return QUARTERS
    with localcontext() as context:
        context.prec = 46
        strengths = [(-4 * sum(map(Decimal.from_float, values))).exp()
                     for values in zip(*recent, strict=True)]
        return tuple(float(x / sum(strengths)) for x in strengths)


def issue(history, past):
    require(len(history) >= 30 and len(past) == min(26, len(history) - 30),
            'incomplete or leaking state')
    recent = history[-6:]
    scale = rms(recent)
    trend = max(-scale, min(scale, mean(recent))) / 2
    components = (tail(0, rms(history)), tail(0, scale), tail(trend, scale), tail(-trend, scale))
    forecasts = [(p, tuple(float(i == j) for i in range(4)))
                 for j, p in enumerate(components)]
    for w in (QUARTERS, weights(past)):
        mixture = [math.sumprod(w, col) for col in zip(*components)]
        mixture[2] = 0.5 + (w[2] - w[3]) * (components[2][2] - 0.5)
        forecasts.append((tuple(mixture), w))
    forecasts.append(((0.5,) * 5, (0.0,) * 4))
    return tuple(forecasts)


def settle(forecasts, y):
    z = mask(y)
    rows = []
    for i, (p, w) in enumerate(forecasts):
        require(0.01 - 1e-15 <= min(p) <= max(p) <= 0.99 + 1e-15
                and tuple(sorted(p, reverse=True)) == p, 'invalid tails')
        require(len(w) == 4 and min(w) >= 0, 'invalid weights')
        if i != 6:
            require(abs(math.fsum(w) - 1) < 1e-14, 'normalization')
            for j in range(5):
                q = math.fsum(w[c] * forecasts[c][0][j] for c in range(4))
                require(abs(q - p[j]) < 1e-14, 'mixture')
        else:
            require(w == (0.0,) * 4 and p == (0.5,) * 5, 'Flat definition')
        errors = [(a - int(b)) ** 2 for a, b in zip(p, z, strict=True)]
        rows.append((z, p, w, mean(errors), errors[2]))
    return tuple(rows)


def replay(boundaries, pair, until=289, fork=False):
    # This call is the sole gateway from the source data to the forecasting function.
    history, past, records = [], deque(maxlen=26), {}
    for k in range(until + 1):
        if k >= 30:
            inputs = (tuple(history), tuple(past))
            quoted = issue(*inputs)
        outcome = spread(boundaries[k], boundaries[k + 1], pair)
        if k >= 30:
            settled = settle(quoted, outcome)
            if fork:
                # A changed event may change its own score and later forecasts only.
                alternate = -3 if outcome > 0 else 3
                alternate_quotes = issue(*inputs)
                alternate_rows = settle(alternate_quotes, alternate)
                require(quoted == alternate_quotes and alternate_rows[0][0] != settled[0][0],
                        'future altered a quote or failed to change outcome')
                require(inputs == (tuple(history), tuple(past)), 'state changed before update')
            records[k] = settled
            past.append(tuple(row[3] for row in settled[:4]))
        history.append(float(outcome))
    return records


def future_tests(boundaries, original):
    tested = []
    for k in (30, 55, 56, 57, 159, 160, 289):
        altered = [dict(row) for row in boundaries]
        for j in range(k + 1, len(altered)):
            for name in altered[j]:
                altered[j][name] = boundaries[k][name] * (2 + j - k)
            for pair in PAIRS:
                # None of the four left symbols is used on the right.
                left = pair.split('-')[0]
                positive = original[pair][k][0][0][2] == '1'
                altered[j][left] *= Fraction(1 if positive else 3, 2)
        for pair in PAIRS:
            result = replay(altered, pair, until=k)
            require(all(result[t] == original[pair][t] for t in range(30, k)),
                    'future changed earlier scores')
            require(all(x[1:3] == y[1:3] and x[0][2] != y[0][2]
                        for x, y in zip(result[k], original[pair][k], strict=True)),
                    'future changed issued forecast, or target sign did not flip')
        tested.append(k)
    return tested


def csv_bytes(dates, records):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(HEADINGS)
    seen = set()
    for k in range(30, 290):
        for pair in PAIRS:
            for name, row in zip(NAMES, records[pair][k], strict=True):
                z, p, w, loss, center = row
                key = (k, pair, name)
                require(key not in seen, 'duplicate')
                seen.add(key)
                writer.writerow((*key, dates[10*k], dates[10*k + 10], z,
                                 *(format(v, '.17g') for v in (*p, *w, loss, center))))
    require(len(seen) == 7280, 'incomplete')
    return stream.getvalue().encode('ascii')


def reliability(events):
    bins = [[] for _ in range(10)]
    for p, z in events:
        bins[math.floor(p * 10)].append((p, z))
    return [dict(bin=i, n=len(group), mean_p=mean(p for p, _ in group) if group else None,
                 rate=mean(z for _, z in group) if group else None)
            for i, group in enumerate(bins)]


def sign(p, z):
    return 0.5 if p == 0.5 else int((p > 0.5) == bool(z))


def evaluate(records):
    ks = range(30, 290)
    metrics, bins = {}, {}
    for i, name in enumerate(NAMES):
        rows = [records[pair][k][i] for k in ks for pair in PAIRS]
        calls = [(p[2], int(z[2])) for z, p, *_ in rows]
        events = [(value, int(bit)) for z, p, *_ in rows for value, bit in zip(p, z)]
        metrics[name] = dict(loss=mean(r[3] for r in rows), p=mean(x for x, _ in calls),
                             rate=mean(y for _, y in calls), center=mean(r[4] for r in rows),
                             sign=mean(sign(*call) for call in calls),
                             ties=sum(x == 0.5 for x, _ in calls),
                             near_ties=sum(0 < abs(x - .5) < 1e-12 for x, _ in calls))
        bins[name] = dict(center=reliability(calls), all=reliability(events))
        require(sum(item['n'] for item in bins[name]['center']) == 1040 and
                sum(item['n'] for item in bins[name]['all']) == 5200, 'missing events')
    def advantage(pairs, dates):
        return mean(mean(records[pair][k][0][3] - records[pair][k][5][3]
                         for pair in pairs) for k in dates)
    groups = [advantage(PAIRS, range(k, k+13)) for k in range(30, 290, 13)]
    best = groups.index(max(groups))
    point = mean(groups)
    radius = 2.093 * statistics.stdev(groups) / math.sqrt(20)
    halves = [advantage(PAIRS, r) for r in (range(30, 160), range(160, 290))]
    singles = {p: advantage((p,), ks) for p in PAIRS}
    omissions = {p: advantage([q for q in PAIRS if q != p], ks) for p in PAIRS}
    stripped = mean(groups[:best] + groups[best+1:])
    rule = {n: metrics[n]['loss'] - metrics['Panel']['loss'] for n in ('Equal', 'Local')}
    rule['Flat_center'] = metrics['Flat']['center'] - metrics['Panel']['center']
    checks = dict(lower=point-radius, first=halves[0], last=halves[1],
                  **{'without_' + key: v for key, v in omissions.items()},
                  strongest_removed=stripped, **rule)
    failed = [label for label, value in checks.items() if value <= 0]
    require(abs(point - (metrics['Plain']['loss'] - metrics['Panel']['loss'])) < 1e-14,
            'weighting mismatch')
    return dict(metrics=metrics, advantage=point, interval=[point-radius, point+radius],
                pairs=singles, groups=groups, strongest_group_one_based=best + 1,
                decision_margins=checks, failed=failed, proceed=not failed, bins=bins)


def save_new(filename, body):
    with (HERE / filename).open('xb') as dest:
        dest.write(body)


def main():
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and
            sys.flags.no_site and sys.flags.dont_write_bytecode, 'use Python 3.12 -B -I -S')
    require(len(sys.argv) == 2 and sys.argv[1] in ('seal', 'build', 'check'), 'seal/build/check')
    mode = sys.argv[1]
    receipt = fingerprint()
    if mode == 'seal':
        save_new(SEAL.name, serialized(dict(utc=datetime.now(timezone.utc).isoformat(),
                                            python=sys.version.split()[0], sha256=receipt)))
        print('sealed', digest(SEAL.read_bytes()))
        return
    require(json.loads(SEAL.read_bytes())['sha256'] == receipt, 'broken seal')
    tests = runpy.run_path(str(HERE / 'synthetic.py'))['run'](sys.modules[__name__])
    raw = DATA.read_bytes()
    require(digest(raw) == HASHES[DATA], 'changed archive')
    dates, boundaries = read_sheet(raw)
    records = {pair: replay(boundaries, pair, fork=True) for pair in PAIRS}
    anchors = future_tests(boundaries, records)
    table = csv_bytes(dates, records)
    result = dict(seal=digest(SEAL.read_bytes()), csv_sha256=digest(table),
                  date_count=len(dates), scored_open=dates[300].isoformat(),
                  scored_end=dates[2900].isoformat(), excluded=dates[2901].isoformat(),
                  missing=0, forked_events=1040, altered_suffix_anchors=anchors,
                  synthetic=tests, **evaluate(records))
    require(receipt == fingerprint(), 'inputs changed during replay')
    for filename, body in (('Reference.csv', table), ('Assessment.json', serialized(result))):
        if mode == 'build':
            save_new(filename, body)
        else:
            require((HERE / filename).read_bytes() == body, 'mismatch ' + filename)
        print(filename, digest(body))


if __name__ == '__main__':
    main()
