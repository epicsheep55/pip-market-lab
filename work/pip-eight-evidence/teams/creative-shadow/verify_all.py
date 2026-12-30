"""Recompute every draw using cached exits and a separate ledger implementation."""
from __future__ import annotations
import csv
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import random
from datetime import datetime, timezone

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import native as n

HERE = Path(__file__).resolve().parent
D, B, H, HOLD = 86_400, 300, 21_600, 259_200


def check(q, start, end, channel, ref):
    exits = set()
    if channel:
        for t in range(start, end, H):
            if q[t-B][3] < min(q[t-B-H*j][3] for j in range(1, 41)):
                exits.add(t+B)
    pools = {k: [] for k in sorted(ref['strata'])}
    for ts in range(start, end, H):
        key = datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m %H')
        if key in pools and q[ts-B][4] >= 500:
            if (channel and ts + B not in exits) or (not channel and ts + B + HOLD <= end):
                pools[key].append(ts)
    for tag, pool in pools.items():
        assert len(pool) == ref['strata'][tag]['available']

    def sell(raw, p, stress):
        return math.floor(raw / 1e9 * p * .999 * (.99 if stress else 1.) * 1e6)

    @lru_cache(maxsize=None)
    def leave(t, amount, qty, stress):
        first = q[t][0]
        cutoff = end if channel else t + HOLD
        for ts in range(t, cutoff, B):
            op, top, bottom, close, _ = q[ts]
            if ts in exits:
                return ts, op
            if bottom <= .88 * first:
                return ts+B, bottom
            if channel:
                floor = .85 * (amount / 1e6 + first * 50000 / 1e9)
                if sell(qty, bottom, stress) / 1e6 - bottom * 50000 / 1e9 <= floor:
                    return ts+B, bottom
            elif top >= 1.18 * first:
                return ts+B, min(close, 1.18*first)
        return cutoff, q[cutoff-B][3]

    def account(signals, stress=False):
        outcomes = []
        cash = math.floor((8 - q[start][0] * .01) * 1e6 + 1e-7)
        gas, closed, held = 10_000_000, start-1, 0
        for t in signals:
            if t <= closed:
                continue
            buy = t+B
            price = q[buy][0]
            room = min(.82, .1*(cash / 1e6 + gas / 1e9 * price)) - 804475 / 1e9 * price
            amount = math.floor(min(room, cash / 1e6) * 100 + 1e-11) * 10_000
            if amount < 420_000 or gas < 1_954_475:
                continue
            raw = math.floor((amount / 1e6) / price * .999 * 1e9)
            # Native exit dates are independent of quantity and the sale haircut.
            args = (amount, raw, stress) if channel else (None, None, None)
            closed, mark = leave(buy, *args)
            held += closed - buy
            change = sell(raw, mark, stress) - amount
            cash += change
            gas -= 100_000
            outcomes.append(change / 1e6 - (mark + price) * 50000 / 1e9)
        return sum(outcomes), len(outcomes), sum(outcomes) - max(outcomes, default=0), held / 3600

    with (HERE / ref['csv']).open(newline='', encoding='utf-8') as f:
        rows = {int(row['draw']): row for row in csv.DictReader(f)}
    rng = random.Random(19)
    digest = hashlib.sha256()
    for idx in range(1, ref['attempts']+1):
        dates = sorted(t for tag, options in pools.items() for t in rng.sample(options, ref['strata'][tag]['wanted']))
        net, fills, no_best, hours = account(dates)
        digest.update(json.dumps([idx, dates, net, fills], separators=(',', ':')).encode() + b'\n')
        assert (idx <= 2000 or len(dates) == fills) == (idx in rows)
        if idx in rows:
            row = rows[idx]
            assert [int(t) for t in row['dates'].split()] == dates
            assert int(row['fills']) == fills
            assert (float(row['net']), float(row['no_best']), float(row['hours'])) == (net, no_best, hours)
            stress, count, _, _ = account(dates, True)
            assert float(row['stress']) == stress and int(row['stress_fills']) == count
    assert digest.hexdigest() == ref['all_draws_sha256']
    print(ref['name'], ref['attempts'], 'base and', len(rows), 'stressed schedules verified independently')


if __name__ == '__main__':
    bars = n.tape('ab')
    for name, result in json.loads((HERE / 'summary.json').read_bytes())['strategies'].items():
        check(bars, *n.bounds('ab'), name == 'Slow SOL channel', result)
