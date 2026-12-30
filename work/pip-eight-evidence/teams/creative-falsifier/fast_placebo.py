"""Offline, retrospective same-hour controls for the original Fast reversal trades."""
from __future__ import annotations

import csv
import io
import json
import math
import statistics
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
import earlier
import native as n
import spot
import tail
from native import CH, D, H, L, S, T, U, ok

LOCK = '1b68972e98d1f3842f0d137dd9c30ea1654eac3c314fcda8ea4fc5d84c5aa6e4'
SCALE = (.20, .05, .12, .015, .015)
FEATURES = ('logprice', 'day', 'week', 'rms', 'six')
LAGS = {'market': 90, 'last_hour': 365}
FEE = 50_000


def verify_inputs():
    raw = (HERE / 'falsifier-freeze.json').read_bytes()
    ok(n.sha(raw) == LOCK, 'freeze changed')
    for name, expected in json.loads(raw)['sha256'].items():
        source = ROOT / name
        ok(source.resolve() == source and n.sha(source.read_bytes()) == expected, name)


@dataclass(frozen=True)
class State:
    logprice: float
    day: float
    week: float
    rms: float
    six: float
    hour: float

    def signal(self):
        return self.six <= -.05 and self.hour > 0


def state(q, t, early):
    """Only completed bars. Missing history raises KeyError, low turnover returns None."""
    if q[t-S][4] < 500:
        return None
    prices = [q[t-i*CH-S][3] for i in range(120 if early else 121)]
    x = prices[1]
    rms = math.sqrt(sum(math.log(prices[j]/prices[j+1])**2 for j in range(1, 29)) / 28)
    return State(math.log(x), math.log(x/prices[5]), math.log(x/prices[29]),
                 rms, prices[0]/x-1, prices[0]/q[t-H-S][3]-1)


def calendar(q, lo, hi, early):
    # The SOL/USDC comparator requires a continuous market tape including its warmup.
    if not early:
        ok(all(t in q for t in range(lo-30*D-S, hi, S)), 'incomplete SOL/USDC tape')
    states, missing = {}, 0
    for t in range(lo, hi-T-S+1, CH):
        try:
            x = state(q, t, early)
        except KeyError:
            if not early:
                raise
            missing += 1
            continue
        if x is not None:
            states[t] = x
    return states, missing


def select(states, signals, lo, comparison):
    """Select dates without a price tape or any realized returns. Earlier decisions only."""
    horizon = LAGS[comparison]
    names = FEATURES if comparison == 'last_hour' else FEATURES[:4]
    reserved, pairs, unmatched = [], [], []
    counts = Counter()
    for t in signals:
        event = states[t]
        ok(event.signal() and (not reserved or t > reserved[-1]), 'out of order')
        options = []
        for lag in range(4, horizon+1):
            c = t - lag*D
            ctl = states.get(c)
            if c < lo:
                counts['outside'] += 1
                continue
            if ctl is None:
                counts['history_or_turnover'] += 1
                continue
            if ctl.signal() or (comparison == 'last_hour' and ctl.six > -.05):
                counts['pattern'] += 1
                continue
            if any(abs(c - other) <= S+T for other in reserved):
                counts['overlap'] += 1
                continue
            diff = [getattr(event, k)-getattr(ctl, k) for k in names]
            scaled = [d/s for d, s in zip(diff, SCALE)]
            if max(map(abs, scaled)) > 2:
                counts['caliper'] += 1
                continue
            distance = sum(d*d for d in scaled)
            options.append((distance, lag, c, diff))
            counts['eligible'] += 1
        if options:
            distance, lag, c, diff = min(options)
            ok(c+S+T < t and (t-c) % D == 0, 'wrong clock')
            pairs.append(dict(t=t, c=c, lag=lag, distance=distance, eligible=len(options),
                              differences=dict(zip(names, diff))))
            reserved.append(c)
        else:
            unmatched.append(t)
        reserved.append(t)
    return pairs, dict(counts), unmatched


def account(q, dates, lo, hi, early, stressed=False):
    """Replay in timestamp order. Never replace a missing outcome with another date."""
    cash = initial = math.floor((8-.01*q[lo][0])*U+1e-7)
    gas = 10_000_000
    last = lo-1
    trades = {}
    skipped = Counter()
    for t in sorted(dates):
        ok(t >= lo and t+S+T <= hi, 'embargo')
        if t <= last:
            skipped['overlap'] += 1
            continue
        if early:
            affordable, why = n.affordability(cash, gas, q[t-S][3], FEE)
            if not affordable:
                skipped[why] += 1
                continue
        a = t+S
        if a not in q:
            skipped['entry missing'] += 1
            continue
        entry = q[a][0]
        u, why = n.affordability(cash, gas, entry, FEE)
        if not u:
            skipped[('changed ' if early else '') + why] += 1
            continue
        try:
            end, sale, reason = n.exit_at(q, a)
        except KeyError as exc:
            return dict(unpriced=t, missing_bar=exc.args[0], skipped=dict(skipped)), trades
        qty = math.floor(u/U/entry*.999*L)
        receipt = math.floor(qty/L*sale*.999*(.99 if stressed else 1)*U)
        fee = FEE*(entry+sale)/L
        cash += receipt-u
        gas -= 2*FEE
        ok(cash >= 0 and gas >= 1_000_000 and t < a < end <= hi, 'funding or dates')
        trades[t] = dict(signal=t, buy=a, sell=end, entry=entry, exit=sale, reason=reason,
                         principal=u, qty=qty, returned=receipt, fee=fee, net=(receipt-u)/U-fee,
                         cash_after=cash, gas_after=gas)
        last = end
    net = sum(x['net'] for x in trades.values())
    fees = sum(x['fee'] for x in trades.values())
    ok(abs((cash-initial)/U - fees - net) < 1e-10, 'ledger')
    changes = [(x['exit']/x['entry']-1)*100 for x in trades.values()]
    summary = dict(n=len(trades), skipped=dict(skipped), net=net, fees=fees,
                   vs_idle=(cash-initial)/U+(gas-10_000_000)*q[hi-S][3]/L,
                   hours=sum(x['sell']-x['buy'] for x in trades.values())/H,
                   mean_raw_pct=statistics.mean(changes) if changes else None)
    return summary, trades


def verify_account(period, lo, hi, missing, signals, result, trades, stressed, stress_trades):
    """Exact fill-by-fill reconciliation with previously published research ledgers."""
    early = period == 'early'
    src = n.read('weekly-early.json' if early else 'native-'+period+'.json')
    if early:
        ok((src['start'], src['end'], src['missing_6h']) == (lo, hi, missing), 'early calendar')
        base = next(x for x in src['rows'] if x['name'] == 'Fast reversal')['cap']
        ok(base['cover'] == len(signals) and not base['pending'], 'early count')
        runs = [(result, trades, base)]
    else:
        ok((src['begin'], src['end']) == (lo, hi) and missing == 0, 'recent calendar')
        base = src['trials'][src['names'].index('Fast reversal')]
        ok(base['counts'] == len(signals), 'recent count')
        runs = [(result, trades, base['primary']), (stressed, stress_trades, base['stress'])]
    names = {} if early else dict(principal='cash_in', qty='raw', returned='cash_out',
                                  cash_after='cash_left', gas_after='gas_left')
    for summary, filled, ledger in runs:
        expected = ledger['closed' if early else 'trades']
        ok(summary['net'] == ledger['net'] and summary['n'] == ledger['n'], 'profit or count')
        ok(summary['skipped'] == ledger['counts' if early else 'skipped'], 'skips')
        ok(summary['vs_idle'] == ledger['against_idle' if early else 'vs_idle'], 'idle')
        ok(list(filled) == [r['signal'] for r in expected], 'changed signals')
        for row, original in zip(filled.values(), expected):
            ok(all(v == original[names.get(k, k)] for k, v in row.items()), 'changed execution')


def compare(q, lo, hi, period, states, signals, comparison, audit):
    pairs, counts, absent = select(states, signals, lo, comparison)
    result = dict(pairs=len(pairs), unmatched=[n.iso(t) for t in absent], candidates=counts)
    if not pairs:
        return dict(result, status='no pairs')
    lags = [row['lag'] for row in pairs]
    result['lag_days'] = [min(lags), statistics.median(lags), max(lags)]
    result['mean_abs_gap'] = {k: statistics.mean(abs(row['differences'][k]) for row in pairs)
                              for k in pairs[0]['differences']}
    ledgers = {}
    for role, key in [('signal','t'), ('control','c')]:
        dates = [row[key] for row in pairs]
        for case, stress in [('base',False), ('stress',True)]:
            report, trades = account(q, dates, lo, hi, period == 'early', stress)
            if len(trades) != len(dates) or 'unpriced' in report or report['skipped']:
                return dict(result, status='incomplete', role=role, case=case, issue=report)
            result.setdefault(case, {})[role] = report
            ledgers[case, role] = trades
    daily = []
    for p in pairs:
        row = dict(period=period, comparison=comparison, signal=n.iso(p['t']),
                   control=n.iso(p['c']), days=p['lag'], distance=p['distance'], eligible=p['eligible'])
        for role, key in [('signal','t'), ('control','c')]:
            t = p[key]
            trade = ledgers['base',role][t]
            row.update({role+'_'+k: getattr(states[t], k) for k in (*FEATURES, 'hour')})
            row[role+'_end'] = n.iso(trade['sell'])
            row[role+'_exit'] = trade['reason']
            row[role+'_raw_pct'] = 100*(trade['exit']/trade['entry']-1)
            row[role+'_net'] = trade['net']
            row[role+'_stress'] = ledgers['stress',role][t]['net']
        row['difference'] = row['signal_net'] - row['control_net']
        daily.append(dict(sell=ledgers['base','signal'][p['t']]['sell'], net=row['difference']))
        audit.append(row)
    for case in ('base', 'stress'):
        r = result[case]
        r['difference'] = r['signal']['net']-r['control']['net']
    spreads = [x['net'] for x in daily]
    ok(abs(sum(spreads)-result['base']['difference']) < 1e-10, 'pairing')
    result.update(status='complete', ahead=sum(x>0 for x in spreads),
                  omit_best=sum(spreads)-max(spreads), interval=n.ci(daily, lo, hi))
    return result


def window(q, period, audit):
    early = period == 'early'
    lo, hi = (n.stamp('2021-01-01'), n.stamp('2025-01-01')) if early else n.bounds(period)
    states, missing = calendar(q, lo, hi, early)
    candidates = [t for t, x in states.items() if x.signal()]
    base, trades = account(q, candidates, lo, hi, early)
    stress, stressed = account(q, candidates, lo, hi, early, True)
    verify_account(period, lo, hi, missing, candidates, base, trades, stress, stressed)
    result = dict(begin=n.iso(lo), end_exclusive=n.iso(hi), missing_history=missing,
                  signals=len(candidates), original=base, resized_stress=stress)
    for comparison in LAGS:
        result[comparison] = compare(q, lo, hi, period, states, list(trades), comparison, audit)
    return result


def rounded(data):
    if isinstance(data, dict):
        return {k: rounded(v) for k, v in data.items()}
    if isinstance(data, list):
        return [rounded(x) for x in data]
    if isinstance(data, float):
        return round(data, 10)
    return data


def deposit(name, data):
    path = HERE / name
    ok(path.resolve() == path and path.parent == HERE, 'destination')
    if path.exists():
        ok(path.read_bytes() == data, 'replay mismatch '+name)
    else:
        with path.open('xb') as f:
            f.write(data)
    print(name, n.sha(data))


def main():
    verify_inputs()
    result, audit = {}, []
    result['early'] = window(earlier.load(), 'early', audit)
    later = {}
    for month in spot.months('2024-10', '2026-11'):
        later.update(spot.spool('SOLUSDC', month))
    later.update(tail.load_tail())
    for period in ('dev', 'a', 'b', 'ab', 'dec'):
        result[period] = window(later, period, audit)
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=list(audit[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rounded(audit))
    deposit('fast-pairs.csv', out.getvalue().encode('ascii'))
    deposit('fast-results.json', n.dump(rounded(result)))
    for period, row in rounded(result).items():
        print(period, row['original']['n'], row['original']['net'], row['resized_stress']['net'])
        for name in LAGS:
            x = row[name]
            if x['status'] != 'complete':
                print(' ', name, x['status'], x.get('issue'))
                continue
            print(' ', name, x['pairs'], x['ahead'], x['base']['signal']['net'],
                  x['base']['control']['net'], x['base']['difference'], x['interval'],
                  x['omit_best'], x['stress']['difference'])


if __name__ == '__main__':
    main()
