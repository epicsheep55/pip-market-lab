"""Local PIP Round 1 source verification and independent opportunity calendar."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PROTOCOL = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
LEDGERS = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
HOUR = 3600
CASH = 8_000_000
ROLES = tuple(range(1, 13))
GROUPS = ('majors', 'solana')
PERIODS = ('explore', 'validation', 'later')


def check(test, problem='unexpected evidence'):
    if not test:
        raise ValueError(problem)


def runtime():
    check(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode, 'use Python 3.12 -B -I -S')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path, key):
    check(path == path.resolve())
    raw = path.read_bytes()
    check(digest(raw) == key, 'source digest ' + path.name)
    return raw


def seal(name, data):
    target = HERE / name
    check(target == target.resolve() and target.parent == HERE)
    payload = (json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':')) + '\n').encode()
    if not target.exists():
        with target.open('xb') as handle:
            handle.write(payload)
    check(target.read_bytes() == payload, 'different saved object ' + name)
    return digest(payload)


def start(month):
    return int(datetime.fromisoformat(month+'-01').replace(tzinfo=timezone.utc).timestamp())


def ym(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m')


def read_original():
    rules = json.loads(pinned(LAB / 'protocol.json', PROTOCOL))['data']
    check(rules['start'] == CASH and len(rules['hours']) == len(rules['arms']) == 12)
    for name, sha in rules['rules'].items():
        pinned(LAB / 'engine' / name, sha)
    root = LAB / 'run01'
    log = json.loads(pinned(root / 'receipt.json', LEDGERS))
    check(log['plan'] == PROTOCOL and sorted(r['worker'] for r in log['records']) == list(ROLES))
    reports = json.loads(pinned(root / 'outcomes.json', log['digest']))
    ledgers = {}
    for record in log['records']:
        i = record['worker']
        book = json.loads(pinned(root / f'arm-{i:02d}.json', record['sha']))
        check(book['arm'] == i and book['plan'] == PROTOCOL)
        for group in GROUPS:
            arm = book['books'][group]
            check(arm['id'] == i and arm['label'] == rules['arms'][i-1])
            check(arm['duration'] == rules['hours'][i-1])
            for case in arm['outcomes']:
                who = (case['group'], case['phase'], case['scenario'], case['id'])
                check(who not in ledgers and group == who[0] and who[-1] == i)
                ledgers[who] = case
    check(len(ledgers) == len(reports) == 216)
    seen = set()
    for report in reports:
        key = (report['group'], report['phase'], report['scenario'], report['id'])
        check(key not in seen and report == {k: v for k, v in ledgers[key].items() if k != 'trades'})
        seen.add(key)
    return rules, ledgers


def choices(symbols, payload):
    # Compute every role directly from the archived six-hour feature vector.
    values = {s: v for s, v in zip(symbols, payload[2], strict=True) if v is not None}
    ranking = {role: [] for role in ROLES}
    if len(values) >= 4:
        broad = sum(v[2] > 0 for v in values.values()) / len(values)
        for ticker, v in values.items():
            f1, f6, f24, f72, week, high, ratio, flow, noise, rsi, _, z, ma, old, _ = v
            upswing = f24 > 0 and f6 > 0
            below = z <= -1.75 and rsi < .4
            strong = ticker[:-4] in ('BTC', 'BNB', 'ETH', 'SOL')
            scores = (
                (upswing, f24),
                (week > 0 and f6 < -.015 and f1 > 0, -f6),
                (high > 0 and ratio > 1.25, high),
                (flow > .54 and ratio >= 1.2 and f6 > 0, flow),
                (strong and week > 0 and f24 >= 0, week),
                (ratio >= 2 and .005 < f6 < .1, ratio),
                (.5 < rsi < .8 and ma > 0 >= old, ma),
                (payload[1] is not None and payload[1] <= 35 and f1 > 0 and f24 < 0, -f24),
                (below, -z),
                (week > 0 and f72 > 0, week + f72/2),
                ((broad >= .6 and upswing) or (broad <= .4 and z < -1.75 and rsi < .4),
                 f24 if broad >= .6 else -z),
                (noise < .004 and ratio > 1.5 and high > 0 and flow > .5, high/(.0001+noise)))
            for role, (condition, score) in enumerate(scores, 1):
                if condition:
                    ranking[role].append((-score, ticker))
    return {k: min(v)[1] if v else None for k,v in ranking.items()}


def load_market(group, rules):
    docs = {suffix: pinned(LAB / 'inputs' / (group+'.'+suffix), stamp)
            for suffix, stamp in rules['sources'][group].items()}
    meta = json.loads(docs['json'])
    check(meta['group'] == group and meta['sha'] == digest(docs['bin']))
    symbols = meta['symbols']
    check(meta['end'] - meta['start'] == HOUR * meta['hours'])
    check(len(symbols) == len(set(symbols)) == 7)
    records = struct.iter_unpack('<7d', docs['bin'])
    prices = {}
    for sym in symbols:
        prices[sym] = {}
        for t in range(meta['start'], meta['end'], HOUR):
            o, h, l, c, q, n, buys = next(records)
            if o == 0:
                check(h == l == c == q == n == buys == 0)
                prices[sym][t] = None
            else:
                check(0 < l <= min(o, c) <= max(o, c) <= h and q > 0 and n > 0 and 0 <= buys <= q)
                prices[sym][t] = o, l
    check(next(records, None) is None)
    signals = {}
    for i, raw in zip(range(168, meta['hours'], 6), docs['jsonl'].splitlines(), strict=True):
        values = json.loads(raw)
        check(values[0] == i)
        signals[meta['start'] + i*HOUR] = choices(symbols, values)
    return prices, signals


def archived_price(clock, d, hold):
    # The final opening is the exit itself. Never consult that hour's later low.
    begin = d + HOUR
    first = clock[begin]
    if first is None:
        return 'no_entry', begin, None
    horizon = begin + hold * HOUR
    threshold = first[0] * .85
    for t in range(begin, horizon + HOUR, HOUR):
        bar = clock[t]
        if bar is None:
            return 'unpriced', t, None
        if t == horizon:
            return 'time', t, bar[0]/first[0]
        if bar[1] <= threshold:
            return 'stop', t, min(.85, bar[0]/first[0])
    raise ValueError('missing scheduled exit')


def legacy_credit(ticket, ratio, bps):
    return math.floor(ticket * ((10000-bps)/10000)**2 * ratio)


def standard_book(group, phase, case, role, prices, signals, rules, expected):
    name, bps, fee = case
    index = PERIODS.index(phase)
    left, right = rules['periods'][group][index:index+2]
    a, b = start(left), start(right)
    hold = rules['hours'][role-1]
    latest = -1
    current = high = CASH
    missing = None
    trades, scheduled = [], {}
    drop = 0
    counts = Counter()
    for d in range(a, b, HOUR*6):
        counts['reviews'] += 1
        ticker = signals[d][role]
        if not ticker:
            continue
        counts['signals'] += 1
        if d <= latest:
            counts['overlap'] += 1
            continue
        if d + (hold + 1)*HOUR >= b:
            counts['window_end'] += 1
            continue
        size = min(62, (min(current//10, 820000)-2*fee)//10000)*10000
        if size < 420000:
            counts['too_small'] += 1
            continue
        why, mark, factor = archived_price(prices[ticker], d, hold)
        counts[why] += 1
        row = dict(role=role, symbol=ticker, decision=d, entry=d+HOUR, final=mark,
                   event=why, ratio=factor, original_size=size, original_net=None)
        scheduled[d] = row
        if why == 'no_entry':
            continue
        if why == 'unpriced':
            missing = dict(decision=d, asset=ticker, entry=d+HOUR, unknown=mark, size=size)
            break
        latest = mark
        pnl = legacy_credit(size, factor, bps) - size - 2*fee
        row['original_net'] = pnl
        current += pnl
        high = max(high, current)
        drop = max(drop, high-current)
        trades.append([d, ticker, d+HOUR, mark, why, size, round(factor,12), pnl, current])
    sol = next(name for name in prices if name.startswith('SOLUS'))
    f, l = prices[sol][a+HOUR], prices[sol][b-HOUR]
    hold_sol = legacy_credit(620000, l[0]/f[0], bps)-620000-2*fee if f and l else None
    pnl = [t[7] for t in trades]
    reproduced = dict(audit=dict(counts), group=group, phase=phase, scenario=name, id=role,
                      bps=bps, fee=fee, start=left, end=right, draw=drop, n=len(pnl), hold_sol=hold_sol,
                      unresolved=missing, trades=trades, net=None if missing else sum(pnl),
                      closed_net=sum(pnl), wins=sum(n>0 for n in pnl), flat=pnl.count(0),
                      without_best=sum(pnl)-max(pnl) if len(pnl)>1 else None,
                      cost_total=sum(math.floor(t[5]*t[6]) - t[5] - t[7] for t in trades))
    check(reproduced == expected, (group, phase, name, role, [k for k in expected if expected[k] != reproduced.get(k)]))
    return scheduled


def recover():
    rules, ledgers = read_original()
    totals = Counter()
    markets, records = {}, {}
    for group in GROUPS:
        prices, signals = load_market(group, rules)
        markets[group] = prices
        for phase in PERIODS:
            for role in ROLES:
                for case in rules['scenarios']:
                    k = group, phase, case[0], role
                    events = standard_book(group, phase, case, role, prices, signals, rules, ledgers[k])
                    totals['books'] += 1
                    totals['sales'] += ledgers[k]['n']
                    totals['opportunities'] += len(events)
                    if case[0] == 'standard':
                        records[group,phase,role] = events
                        totals['standard_opportunities'] += len(events)
                        totals['standard_sales'] += ledgers[k]['n']
                        totals['standard_no_entry'] += ledgers[k]['audit'].get('no_entry', 0)
                        totals['standard_unresolved'] += int(ledgers[k]['unresolved'] is not None)
    return rules, markets, records, totals
