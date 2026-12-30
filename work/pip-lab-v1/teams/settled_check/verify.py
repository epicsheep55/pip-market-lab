"""PIP-97 independent integer settlement arithmetic. Only released PIP-96 JSON as input."""
import argparse
import bisect
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys


def require(ok, why):
    if not ok:
        raise ValueError(why)


def number(n, minimum=None):
    require(type(n) is int and (minimum is None or n >= minimum), 'invalid integer')
    return n


UNIT = 10**11
START = 8 * UNIT
TICKET = UNIT * 62 // 100
LAMPORT = 6129
FEE = 50_000 * LAMPORT
NEW = 754_475 * LAMPORT
MICRO = UNIT // 10**6
HOUR = 3600
STRATEGIES = {'A': 'recovery', 'B': 'continuation'}
HAIRCUT = {'standard': 50, 'stress': 150}
NAMES = {'JUPUSDT', 'PYTHUSDT', 'RAYUSDT'}
DATES = [datetime(year, month, 1, tzinfo=timezone.utc)
         for year in range(2024, 2027) for month in range(1, 13)
         if (year, month) >= (2024, 4)]
WINDOWS = {'continuous': DATES, 'first': DATES[:17], 'second': DATES[16:]}
ITERATIONS = 10_000


def receipt(p, q, cost):
    # Round once to a whole micro-unit after applying both variable haircuts.
    top = TICKET * q * (10_000 - HAIRCUT[cost]) ** 2
    bottom = p * 10_000**2 * MICRO
    return MICRO * (top // bottom)


def account(row, edges, cost):
    """Independently reprice completed purchases and reconcile charges even on gaps."""
    monthly = [0] * (len(edges) - 1)
    trades = row['trades']
    require(type(trades) is list and row['status'] in ('resolved', 'unresolved'), 'active status')
    seen = set()
    settled = wins = sold = receipts = 0
    previous = edges[0] - 1
    cash = START
    gap = None
    for t in trades:
        require(gap is None, 'purchase after unknown holding')
        name = t['symbol']
        require(name in NAMES, 'outside all-name universe')
        d, entry = number(t['decision']), number(t['entry'])
        require(previous < d and d % (6 * HOUR) == 0 and entry == d + HOUR
                and d + 49 * HOUR < edges[-1], 'entry order or boundary')
        deposit = 0 if name in seen else NEW
        seen.add(name)
        debit = TICKET + FEE + deposit
        require(deposit == number(t['deposit']) and debit == number(t['debit'])
                and 10 * debit <= cash and 5 * debit <= 4 * UNIT, 'purchase charge or cash')
        p = number(t['entry_price'], 1)
        cash -= debit
        reason = t['reason']
        if reason in ('held_missing', 'exit_missing'):
            require(all(t[k] is None for k in ('exit', 'exit_price', 'gross', 'net', 'duration')),
                    'invented outcome')
            gap = reason
            continue
        exit_time, duration = number(t['exit']), number(t['duration'], 1)
        require(reason in ('time', 'stop') and duration <= 48 and
                (duration == 48 or reason == 'stop') and exit_time == entry + duration * HOUR
                and exit_time < edges[-1], 'sale time or duration')
        previous = exit_time
        proceeds = receipt(p, number(t['exit_price'], 1), cost)
        net = proceeds - debit - FEE
        require(number(t['gross']) == proceeds and number(t['net']) == net, 'sale rounding or net')
        cash += proceeds - FEE
        settled += net
        receipts += proceeds
        sold += 1
        wins += int(net > 0)
        monthly[bisect.bisect_right(edges, exit_time) - 1] += net

    bought = len(trades)
    controls = {'cash': cash, 'bought': bought, 'sold': sold, 'wins': wins,
                'sales': receipts, 'principal': TICKET * bought, 'fees': (bought + sold) * FEE,
                'deposits': NEW * len(seen)}
    for k, expected in controls.items():
        require(number(row[k]) == expected, 'ledger mismatch in ' + k)
    require(row['enough_sales'] is (sold >= 100), 'sales flag')
    require((gap is None) == (bought == sold) == (row['status'] == 'resolved'),
            'unresolved or unsold status conflict')
    gates = row['funding_gates']
    tested, passed, blocked, missing = (number(gates[k], 0)
                                        for k in ('tested', 'passed', 'blocked', 'missing_fill'))
    require(tested == passed + blocked and passed == bought + missing, 'opening gate counts')
    if gap is None:
        require(sum(monthly) == settled == cash - START == number(row['net'])
                and cash == number(row['closing']), 'monthly reconciliation')
    else:
        require(row['closing'] is None and row['net'] is None, 'gap valued')
    condition = dict(status=row['status'], missing_purchases=missing, unsold=bought - sold,
                     gap=gap, sold=sold, wins=wins, net=row['net'], fees=controls['fees'],
                     deposits=controls['deposits'], enough_sales=row['enough_sales'])
    return condition, (None if gap or missing else monthly)


def signs(values):
    return {'positive': sum(x > 0 for x in values), 'zero': values.count(0),
            'negative': sum(x < 0 for x in values)}


def describe(monthly):
    total = sum(monthly)
    adjacent = [x + y for x, y in zip(monthly[:-1], monthly[1:], strict=True)]
    return dict(monthly=monthly, **signs(monthly), total=total,
                without_best_month=total - max([0] + monthly),
                without_best_adjacent=total - max([0] + adjacent),
                erasing_months=sum(total > 0 and value >= total for value in monthly))


def draws(n):
    """One shared stream per window. Multiplicities preserve repeated block selections."""
    rng = Random(19)
    stream = sha256()
    frequencies = Counter()
    for _ in range(ITERATIONS):
        indices = bytes(rng.randrange(n) for _ in range(n))
        stream.update(indices)
        frequencies[tuple(sorted(indices))] += 1
    return stream.hexdigest(), frequencies


def summarize_counts(hist):
    require(sum(hist.values()) == ITERATIONS, 'sample size')
    ordered = sorted(hist.elements())
    return dict(**signs(ordered), ranks=[ordered[k - 1] for k in (500, 5000, 9500)])


def sample(a, b, frequencies):
    require(len(a) == len(b) and len(a) % 2 == 0, 'paired series length')
    blocks = [(sum(a[i:i+2]), sum(b[i:i+2])) for i in range(0, len(a), 2)]
    counts = {k: Counter() for k in ('A', 'B', 'A-B')}
    both = 0
    for indices, repeat in frequencies.items():
        require(len(indices) == len(blocks), 'block length')
        x = sum(blocks[i][0] for i in indices)
        y = sum(blocks[i][1] for i in indices)
        counts['A'][x] += repeat
        counts['B'][y] += repeat
        counts['A-B'][x-y] += repeat
        if x > 0 and x > y:
            both += repeat
    return both, {k: summarize_counts(h) for k, h in counts.items()}


def examine(data):
    require(sys.version_info[:2] == (3, 12), 'requires Python 3.12')
    outcomes = {}
    for w, dates in WINDOWS.items():
        edges = [int(d.timestamp()) for d in dates]
        months = [d.strftime('%Y-%m') for d in dates[:-1]]
        digest, stream = draws(len(months) // 2)
        item = dict(months=months, blocks=len(months) // 2, draws_sha256=digest, costs={})
        outcomes[w] = item
        for c in HAIRCUT:
            original, values = {}, {}
            for label, strategy in STRATEGIES.items():
                key = '/'.join((w, c, strategy, 'all'))
                original[label], values[label] = account(data['accounts'][key], edges, c)
            ok = all(series is not None for series in values.values())
            cost = dict(available=ok, original=original, series=None, A_above_cash_and_B=None)
            item['costs'][c] = cost
            if not ok:
                continue
            a, b = values['A'], values['B']
            values['A-B'] = [x-y for x, y in zip(a, b, strict=True)]
            joint, summaries = sample(a, b, stream)
            cost['A_above_cash_and_B'] = joint
            cost['series'] = {k: dict(**describe(v), resampled=summaries[k])
                              for k, v in values.items()}
    return dict(units_per_usd=UNIT, repetitions=ITERATIONS, windows=outcomes)


def unique(items):
    d = dict(items)
    require(len(items) == len(d), 'duplicate key')
    return d


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledgers', required=True, type=Path)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    source = args.ledgers.read_bytes()
    digest = sha256(source).hexdigest()
    require(digest == args.sha256.lower(), 'unexpected ledger digest')
    result = examine(json.loads(source, object_pairs_hook=unique))
    print(json.dumps(dict(ledger_sha256=digest, **result), indent=2))


if __name__ == '__main__':
    main()
