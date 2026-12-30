"""Read-only archive replay for one frozen, long-only channel rule."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from math import floor
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
PARENT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(PARENT))
import native as n

S, CH, L, U = n.S, n.CH, n.L, n.U
LONG, SHORT = 80, 40
START_GAS = 10_000_000
FREEZE = HERE / 'freeze.json'


class Incomplete(Exception):
    """An absent observation invalidates the entire period."""


def source_hashes():
    files = [HERE / f for f in ('Protocol.md', 'trend.py', 'test_trend.py')]
    files += [PARENT / f for f in ('native.py', 'spot.py', 'tail.py', 'Native.md', 'Protocol.md')]
    return {p.relative_to(PARENT).as_posix(): n.sha(p.read_bytes()) for p in files}


def save(name, data):
    path = HERE / name
    raw = (json.dumps(data, allow_nan=False, indent=2, sort_keys=True) + '\n').encode()
    if path.exists():
        n.ok(path.read_bytes() == raw, 'replay mismatch in ' + name)
    else:
        with path.open('xb') as f:
            f.write(raw)


def signals(q, lo, hi):
    n.ok(lo % CH == hi % CH == 0 and hi > lo, 'misaligned test period')
    for t in range(lo - LONG * CH - S, hi, S):
        if t not in q:
            raise Incomplete('missing five-minute bar at ' + n.iso(t))
    entries, exits = [], set()
    for t in range(lo, hi, CH):
        prev = [q[t - i * CH - S][3] for i in range(1, LONG + 1)]
        price, turnover = q[t - S][3:]
        if price > max(prev) and turnover >= 500:
            entries.append(t)
        if price < min(prev[:SHORT]):
            exits.add(t + S)
    return entries, exits


def proceeds(qty, price, fr):
    return floor(qty / L * price * (1 - fr.bps / 10000) * (1 - fr.extra / 10000) * U)


def close_trade(q, buy, hi, exits, qty, principal, fr):
    price = q[buy][0]
    basis = principal / U + price * fr.fee / L
    for k in range(buy, hi, S):
        if k in exits:
            return k, q[k][0], 'channel'
        low = q[k][2]
        if low <= price * .88 or proceeds(qty, low, fr) / U - low * fr.fee / L <= .85 * basis:
            return k + S, low, 'stop'
    return hi, q[hi - S][3], 'scheduled close'


def replay(q, lo, hi, cal, fr):
    entries, exits = cal
    first = q[lo][0]
    cash = initial = floor((8 - .01 * first) * U + 1e-7)
    n.ok(cash >= 0 and cash / U + .01 * first <= 8 + 1e-9, 'opening cash')
    gas, latest = START_GAS, lo - 1
    skip, trades = Counter(), []
    for t in entries:
        if t <= latest:
            skip['overlap'] += 1
            continue
        buy = t + S
        price = q[buy][0]
        principal, reason = n.affordability(cash, gas, price, fr.fee)
        if not principal:
            skip[reason] += 1
            continue
        equity = cash / U + gas / L * price
        cap = min(.82, .1 * equity)
        debit = principal / U + (n.TEMP + fr.fee) / L * price
        n.ok(.42 <= principal / U and debit <= cap + 1e-12, 'entry limit')
        qty = floor((principal / U) / price * (1 - fr.bps / 10000) * L)
        sell, price_out, why = close_trade(q, buy, hi, exits, qty, principal, fr)
        received = proceeds(qty, price_out, fr)
        n.ok(0 < qty and 0 <= received and lo <= t < buy < sell <= hi, 'invalid settlement')
        gas -= 2 * fr.fee
        cash += received - principal
        n.ok(gas >= 1_000_000 and cash >= 0, 'insufficient balance')
        fees = (price + price_out) * fr.fee / L
        net = (received - principal) / U - fees
        trades.append(dict(signal=t, buy=buy, sell=sell, buy_utc=n.iso(buy), sell_utc=n.iso(sell),
                           entry=price, exit=price_out, cash_in=principal, raw=qty, cash_out=received,
                           fee=fees, net=net, reason=why, cap=cap, all_in=debit,
                           gas_left=gas, cash_left=cash))
        latest = sell
    amounts = [x['net'] for x in trades]
    total = sum(amounts)
    fees = sum(x['fee'] for x in trades)
    n.ok(abs((cash - initial) / U - fees - total) < 1e-9, 'settlement mismatch')
    final = q[hi - S][3]
    mark = cash / U + gas / L * final
    passive = initial / U + START_GAS / L * final
    best = max(amounts, default=0)
    return dict(n=len(trades), wins=sum(v > 0 for v in amounts), net=total,
                best=best, no_best=total - best, fees=fees, pre_network=(cash - initial) / U,
                vs_idle=mark - passive, ending_dollars=mark, passive_dollars=passive,
                gas=gas, skipped=dict(skip), trades=trades)


def study(q, period):
    lo, hi = n.bounds(period)
    try:
        cal = signals(q, lo, hi)
    except Incomplete as err:
        return dict(error=str(err)), dict.fromkeys(('n', 'wins', 'net', 'stress', 'no_best'))
    primary = replay(q, lo, hi, cal, n.CASES['primary'])
    stressed = replay(q, lo, hi, cal, n.CASES['stress'])
    hold = n.path(q, [lo], lo, hi, n.CASES['primary'], benchmark=True)
    result = dict(lo=lo, hi=hi, primary=primary, stress=stressed,
                  interval=n.ci(primary['trades'], lo, hi), hold=hold, idle_net=0,
                  required_bars=(hi - lo + LONG * CH + S) // S)
    short = {key: primary[key] for key in ('n', 'wins', 'net', 'no_best')}
    short['stress'] = stressed['net']
    return result, short


def main():
    if sys.argv[1:] == ['--freeze']:
        n.ok(not FREEZE.exists(), 'already frozen')
        save('freeze.json', dict(frozen_utc=datetime.now(timezone.utc).isoformat(), hashes=source_hashes()))
        return
    n.ok(sys.argv[1:] == [], 'unexpected arguments')
    n.ok(json.loads(FREEZE.read_bytes())['hashes'] == source_hashes(), 'source changed')
    ledger, periods = {}, {}
    for archive, windows in [('dev', ('dev',)), ('ab', ('a', 'b', 'ab')), ('dec', ('dec',))]:
        q = n.tape(archive)
        for period in windows:
            ledger[period], periods[period] = study(q, period)
            print(period, periods[period], flush=True)
        del q
    save('ledger.json', ledger)
    save('summary.json', dict(
        name='Slow SOL channel',
        method='Buy a 20-day closing high and sell a 10-day closing low at six-hour decisions, delayed five minutes. Stop at 12% below entry or 15% after costs, whichever triggers first. Liquidate at period end.',
        assumptions='USD 8 includes 0.010 SOL. One capped ticket including refundable wrap funding and entry fee. USD 0.42 minimum. 50,000 lamports and 0.10% per leg. Stress takes an extra 1% on sales.',
        limitations='Historical SOLUSDC spot proxy, sparse episodes, scheduled period-end exits, no verification of live fills. January through November overlaps the two reset periods.',
        strategies_tested=1, periods=periods))


if __name__ == '__main__':
    main()
