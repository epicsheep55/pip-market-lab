"""Independent calculation from Plan.md. Run with the bundled Python 3.12 -B -I."""
from collections import Counter
import csv
import datetime as dt
from decimal import Decimal as D, getcontext
from io import StringIO
from itertools import accumulate
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import BENCH, HERE, SOURCE, digest, load, require

getcontext().prec = 44
PLAN = 'd3025e39cf324f377bee692c40288311effa13bf5acaa6a079927af1023017b8'
BUDGET = D(40000)
COSTS = {'lower': (D('0.35'), D('0.0001')), 'standard': (D(1), D('0.0005')), 'stress': (D(1), D('0.002'))}
SCHEMAS = {
    'Accounts': 'strategy,cost,start,end,cash,net,turnover,fees,buys,closures,drawdown,loss_months,goal_months,blocked,exposed',
    'Months': 'strategy,cost,month,opening,closing,net,turnover,fees,buys,closures,drawdown,daily_min,daily_max,blocked,exposed',
    'Daily': 'date,^GSPC,^IXIC,^DJI,^RUT,above',
    'Trades': 'strategy,cost,entered,sold,opening,cash,net,fees',
}
SCHEMAS['Starts'] = SCHEMAS['Accounts']
FILES = ('archive.py', 'Method.md', 'reference.py', 'challenge.py')


def fixed(name, raw):
    dst = HERE / name
    if not dst.exists():
        with dst.open('xb') as out:
            out.write(raw)
    require(dst.read_bytes() == raw, 'evidence would change ' + name)
    return digest(dst)


def dump(name, values):
    return fixed(name, (json.dumps(values, sort_keys=True, allow_nan=False, indent=2) + '\n').encode('ascii'))


def tabulate(name, rows):
    result = StringIO()
    writer = csv.DictWriter(result, SCHEMAS[name].split(','), lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k: format(v, '.16f') if type(v) is D else v for k, v in row.items()})
    return fixed(name + '.csv', result.getvalue().encode('ascii'))


def signal(series):
    # Every finite positive double is an integer number of units of 2**-1074.
    # Integer prefix differences let us compare with no averaging roundoff.
    ticks = []
    for value in series:
        require(type(value) is float and value > 0 and math.isfinite(value), 'invalid index')
        p, q = value.as_integer_ratio()
        ticks.append(p << (1075 - q.bit_length()))
    sums = list(accumulate(ticks, initial=0))
    return [None if i < 200 else int(200 * v > sums[i] - sums[i-200])
            for i, v in enumerate(ticks, 1)]


def breadth(days, indexes):
    statuses = {k: signal(indexes[k]) for k in BENCH}
    require(all(len(v) == len(days) for v in statuses.values()), 'index length')
    records, agreement = [], []
    for i, day in enumerate(days):
        flags = {k: statuses[k][i] for k in BENCH}
        count = None if None in flags.values() else sum(flags.values())
        records.append(dict(date=str(day), **flags, above=count))
        agreement.append(count)
    return records, agreement


def episodes(first, last, counts):
    # Work in signal-time indices. A transition at i acts at i+1.
    require(0 < first < last < len(counts), 'window outside series')
    held_from = None
    pairs, wait = [], set()
    for i in range(first-1, last-1):
        vote = counts[i]
        require(type(vote) is int and 0 <= vote <= 4, 'unavailable breadth')
        if held_from is None and vote >= 3:
            if pairs and (i+1 - pairs[-1][1]) <= 2:
                wait.add(i+1)
            else:
                held_from = i+1
        elif held_from is not None and vote < 3:
            pairs.append((held_from, i+1))
            held_from = None
    if held_from is not None:
        pairs.append((held_from, last))
    return pairs, wait


def price_episodes(days, spot, first, last, trades, blocked, terms):
    # A pure trade schedule determines the path. Cash released at sale
    # is the previous funded amount times a price ratio less both charges.
    entry_fee, rate = COSTS[terms['cost']]
    balance = BUDGET
    marks, charged, traded, logs = {}, {}, {}, []
    bought = {a for a, _ in trades}
    sold = {b for _, b in trades}
    previous = first-1
    for a, b in trades:
        require(previous < a < b <= last and balance >= 25, 'invalid trade')
        stake = (balance-entry_fee) / (1+rate)
        charged[a] = balance - stake
        traded[a] = stake
        for day in range(a, b+1):
            current = stake * spot[day] / spot[a]
            marks[day] = current * (1-rate) - entry_fee
            require(marks[day] >= 0, 'negative liquidation value')
        charged[b] = entry_fee + current * rate
        traded[b] = current
        logs.append(dict(**terms, entered=str(days[a]), sold=str(days[b]), opening=balance,
                         cash=marks[b], net=marks[b]-balance, fees=charged[a]+charged[b]))
        balance = marks[b]
        previous = b
    require(not blocked.intersection(marks), 'overlapping blocked day')
    current, peak, worst = BUDGET, BUDGET, D(0)
    months = []
    for day in range(first, last+1):
        label = str(days[day])[:7]
        if not months or months[-1]['month'] != label:
            months.append(dict(**terms, month=label, opening=current, turnover=D(0), fees=D(0),
                               buys=0, closures=0, blocked=0, exposed=0, daily_min=D('Infinity'), daily_max=D(0)))
        row = months[-1]
        if day in marks:
            current = marks[day]
        peak = max(current, peak)
        worst = max(worst, 1-current/peak)
        row['daily_min'] = min(row['daily_min'], current)
        row['daily_max'] = max(row['daily_max'], current)
        row['fees'] += charged.get(day, 0)
        row['turnover'] += traded.get(day, 0)
        row['buys'] += int(day in bought)
        row['closures'] += int(day in sold)
        row['exposed'] += int(day in marks and day not in sold)
        row['blocked'] += int(day in blocked)
        row.update(closing=current, net=current-row['opening'], drawdown=worst)
    require(current == balance and len(bought) == len(sold), 'unclosed position')
    require(abs(sum(m['net'] for m in months) - (balance-BUDGET)) < D('1e-28'), 'nonconserving path')
    totals = {k: sum(m[k] for m in months) for k in ['turnover', 'fees', 'buys', 'closures', 'blocked', 'exposed']}
    account = dict(**terms, **totals, start=months[0]['month'], end=months[-1]['month'], cash=balance,
                   net=balance-BUDGET, drawdown=worst, loss_months=sum(m['net'] < 0 for m in months),
                   goal_months=sum(m['net'] >= 4000 for m in months))
    return account, months, logs


def inspect_inputs():
    require(digest(HERE.parent / 'Plan.md') == PLAN, 'plan changed')
    require(json.loads((HERE.parent / 'Seal.json').read_bytes())['sha256'] == {'Plan.md': PLAN, **SOURCE}, 'seal mismatch')
    return dict(calculation={k: digest(HERE / k) for k in FILES}, source=SOURCE, plan=PLAN)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def lock():
    meta = inspect_inputs()
    target = HERE / 'Frozen.json'
    if target.exists():
        utc = json.loads(target.read_bytes())['utc']
    else:
        utc = now()
    print('preflight', dump('Frozen.json', dict(**meta, utc=utc)))


def calculate():
    meta = inspect_inputs()
    seal = json.loads((HERE / 'Frozen.json').read_bytes())
    require(meta == {k: v for k, v in seal.items() if k != 'utc'}, 'calculation changed')
    out = {name: [] for name in SCHEMAS}
    days, values, archive = load()
    spots = list(map(D.from_float, values['SPY']))
    out['Daily'], counts = breadth(days, values)
    indices = [i for i, day in enumerate(days) if dt.date(2016, 1, 4) <= day <= dt.date(2026, 6, 30)]
    monthly = {}
    for i in indices:
        monthly.setdefault(str(days[i])[:7], []).append(i)
    ranges = list(monthly.values())
    require(len(ranges) == 126 and len(counts) == 2902, 'unexpected periods')
    windows = [(indices[0], indices[-1])] + [(ranges[i][0], ranges[i+11][-1]) for i in range(115)]
    omission = {}
    for first, last in windows:
        for name in ('breadth', 'spy'):
            pairs, wait = episodes(first, last, counts) if name == 'breadth' else ([(first,last)], set())
            for cost in COSTS:
                terms = dict(strategy=name, cost=cost)
                acct, months, trades = price_episodes(days, spots, first, last, pairs, wait, terms)
                if (first, last) == windows[0]:
                    out['Accounts'].append(acct)
                    out['Months'].extend(months)
                    out['Trades'].extend(trades)
                    if name == 'breadth' and trades:
                        best = max(range(len(trades)), key=lambda i: trades[i]['net'])
                        subset = pairs[:best] + pairs[best+1:]
                        other, _, _ = price_episodes(days, spots, first, last, subset, wait, terms)
                        omission[cost] = dict(entered=trades[best]['entered'], sold=trades[best]['sold'],
                                              best_net=float(trades[best]['net']), remaining_cash=float(other['cash']))
                else:
                    out['Starts'].append(acct)
    files = {k: dict(rows=len(v), sha256=tabulate(k, v)) for k, v in out.items()}
    last_moves = {}
    for k in BENCH:
        z = list(map(D.from_float, values[k]))
        last_moves[k] = dict(day=float(z[-1]/z[-2]-1), sessions_21=float(z[-1]/z[-22]-1),
                             mean_distance=float(200*z[-1]/sum(z[-200:])-1))
    receipt = dict(frozen_sha256=digest(HERE/'Frozen.json'), files=files, archive=archive,
                   first_full=str(days[199]), last=str(days[-1]), last_above=counts[-1],
                   breadth_counts={str(i): v for i, v in Counter(counts).items()},
                   historical_session_count=len(indices), final_changes=last_moves, skip_best=omission)
    dest = HERE / 'Independent.json'
    receipt['utc'] = json.loads(dest.read_bytes())['utc'] if dest.exists() else now()
    print('sealed outputs', dump('Independent.json', receipt))
    print('rows', {k: len(v) for k, v in out.items()})


if __name__ == '__main__':
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode and __debug__, 'use bundled 3.12 -B -I')
    if sys.argv[1:] == ['lock']:
        lock()
    elif sys.argv[1:] == ['replay']:
        calculate()
    else:
        raise SystemExit('Use lock then replay')
