"""Local public spot study. Run with -B. No account or exchange connection."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(STUDY))
import earlier
import native as n
import spot
import tail
from native import S, D, U, L, stamp, iso

PLAN = 'bb2ca1a1acbdd2ee0fc65626c5daf2c33dd09e28a2a5fda50b4c7db32adab6e5'
WEEK = 7 * D
HOLD = 8 * WEEK
FEE = 50_000
INITIAL_GAS = 10_000_000
SPLITS = {
    **{str(y): (f'{y}-01-01', f'{y + 1}-01-01') for y in range(2021, 2026)},
    '2026a': ('2026-01-01', '2026-06-01'),
    '2026b': ('2026-06-01', '2026-12-01'),
    '2026dec': ('2026-12-01', '2026-12-25'),
    'earlier': ('2021-01-01', '2025-01-01'),
    'recent': ('2025-01-01', '2026-12-25'),
}


@dataclass(frozen=True)
class Costs:
    full: bool = False
    stress: bool = False
    constant: bool = False

    def rate(self, px):
        return 61.29 if self.constant else px

    def allowed(self, cash, gas, px):
        return n.affordability(cash, gas, self.rate(px), FEE, full=self.full)

    def fee(self, px):
        return FEE / L * self.rate(px)

    def proceeds(self, qty, px):
        # qty is integer lamports. Round down once to micro USDC.
        return math.floor(qty / L * px * .999 * (.99 if self.stress else 1) * U)


CASES = {
    'primary': Costs(),
    'stress': Costs(stress=True),
    'full': Costs(full=True),
    'full_stress': Costs(full=True, stress=True),
    'fixed': Costs(constant=True),
    'fixed_stress': Costs(constant=True, stress=True),
    'fixed_full': Costs(constant=True, full=True),
}


def monday(t):
    return t % D == 0 and datetime.fromtimestamp(t, timezone.utc).weekday() == 0


def levels(q, t):
    # Latest mark and twelve strictly earlier observations. No post-decision bar.
    p = [q[t - j * WEEK - S][3] for j in range(13)]
    bottom, top = min(p[1:]), max(p[1:])
    middle = (bottom + top) / 2
    buy = top > bottom and p[1] <= middle < p[0] and q[t - S][4] >= 500
    sell = p[0] <= bottom + (top - bottom) / 4
    return buy, sell


def signals(q, lo, hi):
    candidates = []
    skipped = Counter()
    for t in range(lo, hi, D):
        if not monday(t):
            continue
        if t + S + HOLD > hi:
            skipped['embargo'] += 1
            continue
        try:
            use = levels(q, t)[0]
        except KeyError:
            skipped['missing_marks'] += 1
            continue
        if use:
            candidates.append(t)
        else:
            skipped['no_signal'] += 1
    return candidates, dict(skipped)


def resolve(q, start, size, qty, costs):
    """Follow the position bar by bar. KeyError makes the entire run incomplete."""
    threshold = .85 * (size / U + costs.fee(q[start][0]))
    for moment in range(start, start + HOLD, S):
        bar = q[moment]
        if costs.proceeds(qty, bar[2]) / U - costs.fee(bar[2]) <= threshold:
            return moment + S, bar[2], 'stop'
        # At Monday 00:00, the channel signal uses only the preceding close.
        # Monitor the intervening five-minute bar before a scheduled sale.
        if monday(moment) and moment + S < start + HOLD and levels(q, moment)[1]:
            return moment + S, q[moment + S][0], 'channel'
    return start + HOLD, q[start + HOLD - S][3], 'time'


def resample(trades, lo, hi, reps=10_000):
    days = [0.] * ((hi - lo + D - 1) // D)
    for tr in trades:
        days[(tr['sell'] - lo - 1) // D] += tr['net']
    if len(days) < 56 or not trades:
        return None
    blocks, tail_days = divmod(len(days), 56)
    x = days + days
    sums = [sum(x[i:i + 56]) for i in range(len(days))]
    left = [sum(x[i:i + tail_days]) for i in range(len(days))]
    rng = random.Random(19)
    totals = sorted(sum(rng.choice(sums) for _ in range(blocks)) + rng.choice(left)
                    for _ in range(reps))
    return [totals[int(.025 * reps)], totals[int(.975 * reps) - 1]]


def replay(q, lo, hi, ticks, costs, benchmark=False):
    mark = costs.rate(q[lo][0])
    gas = INITIAL_GAS
    cash = opening = math.floor((8 - .01 * mark) * U + 1e-7)
    n.ok(0 <= cash and cash / U + .01 * mark <= 8 + 1e-9, 'opening budget')
    trades = []
    skipped = Counter()
    last = lo - 1
    pending = None
    for t in ([lo] if benchmark else ticks):
        if t <= last:
            skipped['overlap'] += 1
            continue
        start = t + S
        n.ok(lo <= t < start < hi and (benchmark or start + HOLD <= hi), 'split')
        if not benchmark:
            pre, reason = costs.allowed(cash, gas, q[t - S][3])
            if not pre:
                skipped[reason] += 1
                continue
        if start not in q:
            skipped['missing_fill'] += 1
            continue
        entry = q[start][0]
        size, reason = costs.allowed(cash, gas, entry)
        if not size:
            skipped['fill_' + reason] += 1
            continue
        qty = math.floor(size / U / entry * .999 * L)
        bound = min(.82, .1 * (cash / U + gas / L * costs.rate(entry)))
        debit = size / U + (FEE + n.TEMP) / L * costs.rate(entry)
        n.ok(size >= 420_000 and size <= cash and debit <= bound + 1e-10, 'debit')
        n.ok(qty > 0 and gas - FEE - n.TEMP >= 1_000_000 + 3 * FEE, 'remaining gas')
        try:
            if benchmark:
                end, sale, why = hi, q[hi - S][3], 'passive'
            else:
                end, sale, why = resolve(q, start, size, qty, costs)
        except KeyError as exc:
            pending = dict(start=iso(start), first_missing=iso(exc.args[0]),
                           principal_micro=size, qty_lamports=qty)
            break
        n.ok(start < end <= hi, 'exit outside period')
        received = costs.proceeds(qty, sale)
        fees = costs.fee(entry) + costs.fee(sale)
        net = (received - size) / U - fees
        cash += received - size
        gas -= 2 * FEE
        n.ok(gas >= 1_000_000 and cash >= 0, 'insolvent')
        trades.append(dict(signal=t, buy=start, sell=end, start_utc=iso(start), end_utc=iso(end),
                           entry=entry, exit=sale, reason=why, buy_micro=size, qty_lamports=qty,
                           returned_micro=received, fee=fees, net=net, debit=debit, cap=bound,
                           days=(end - start) / D, cash_micro=cash, gas_lamports=gas))
        last = end
    vals = [tr['net'] for tr in trades]
    paid = sum(tr['fee'] for tr in trades)
    n.ok(abs(sum(vals) - ((cash - opening) / U - paid)) < 1e-9, 'settlement')
    out = dict(n=len(trades), wins=sum(v > 0 for v in vals), skipped=dict(skipped), pending=pending,
               trades=trades, reasons=dict(Counter(tr['reason'] for tr in trades)),
               net=None, vs_idle=None, no_best=None, fees=None, interval=None,
               median_days=None, ending=None, idle=None, gross=None, friction=None)
    if pending or hi - S not in q or (benchmark and skipped.get('missing_fill')):
        return out
    final = costs.rate(q[hi - S][3])
    ending = cash / U + gas / L * final
    idle = opening / U + INITIAL_GAS / L * final
    gross = sum(tr['buy_micro'] / U * (tr['exit'] / tr['entry'] - 1) for tr in trades)
    out.update(net=sum(vals), fees=paid, no_best=sum(vals) - max(vals, default=0),
               ending=ending, idle=idle, vs_idle=ending - idle, gross=gross, friction=gross - sum(vals),
               median_days=median(tr['days'] for tr in trades) if vals else None)
    if costs == CASES['primary'] and not benchmark:
        out['interval'] = resample(trades, lo, hi)
    return out


def study(q, label):
    lo, hi = map(stamp, SPLITS[label])
    ticks, skipped = signals(q, lo, hi)
    missing = [t for t in range(lo, hi, S) if t not in q]
    output = dict(start=iso(lo), exclusive_end=iso(hi), missing_bars=len(missing),
                  first_gap=iso(missing[0]) if missing else None,
                  missing_warmup_bars=sum(t not in q for t in range(lo - 12 * WEEK - S, lo, S)),
                  signals=[iso(t) for t in ticks], calendar=skipped)
    for name, costs in CASES.items():
        output[name] = dict(active=replay(q, lo, hi, ticks, costs),
                            passive=replay(q, lo, hi, ticks, costs, True))
    return output


def run():
    n.ok(hashlib.sha256((HERE / 'Plan.md').read_bytes()).hexdigest() == PLAN, 'plan changed')
    out = {'plan_sha256': PLAN, 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'inputs': n.hashes(['earlier.py', 'historical-index.json', 'native.py', 'spot.py', 'tail.py']),
           'data': {}}
    for early in (True, False):
        if early:
            q = earlier.load()
        else:
            q = {}
            for month in spot.months('2024-10', '2026-11'):
                q.update(spot.spool('SOLUSDC', month))
            q.update(tail.load_tail())
        for label, (a, b) in SPLITS.items():
            if (a < '2025-01-01') != early:
                continue
            stats = out['data'][label] = study(q, label)
            active = stats['primary']['active']
            print(label, 'gaps', stats['missing_bars'], 'signals', len(stats['signals']),
                  'closed', active['n'], 'net', active['net'], 'pending', active['pending'], flush=True)
        del q
    (HERE / 'Results.json').write_bytes(n.dump(out) + b'\n')


if __name__ == '__main__':
    run()
