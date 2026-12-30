"""PIP-172 independent dated replay. Uses only the two public binary panels and their headers."""
import calendar
import csv
import json
import statistics
import sys
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction
from itertools import combinations
from io import StringIO
from decoder import HERE, PUBLIC, HEADERS, panel, sha


SEAL = '7708ee8265e076659346b2f76864ef7f72a3446876685dd3657c62bd1027470d'
WINDOWS = {
    'majors': ('2024-08', '2025-08', '2026-02', '2026-08'),
    'solana': ('2025-01', '2025-12', '2026-06', '2026-12'),
}
COST = {'standard': (20, 3100), 'stress': (50, 6200)}
INITIAL, PRINCIPAL = 8_000_000, 620_000
MONEY = 'integer millionths USD'


def hour(ym):
    return calendar.timegm(datetime.fromisoformat(ym + '-01').timetuple()) // 3600


def month(h):
    return datetime.fromtimestamp(3600*h, UTC).strftime('%Y-%m')


def audited_files():
    plan = HERE.parent / 'Plan.md'
    files = [plan, HERE / 'decoder.py', HERE / 'replicate.py']
    for group in HEADERS:
        files.extend(PUBLIC / (group + ext) for ext in ['.json', '.bin'])
    receipt = {f.name: sha(f.read_bytes()) for f in files}
    assert receipt['Plan.md'] == SEAL
    return receipt


def frozen(name, data):
    destination = HERE / name
    if destination.exists():
        assert destination.read_bytes() == data, f'Conflict with previous file {name}'
    else:
        with destination.open('xb') as fd:
            fd.write(data)
    return sha(data)


def as_json(data):
    return (json.dumps(data, sort_keys=True, allow_nan=False, indent=2) + '\n').encode('ascii')


def save_csv(name, rows):
    columns = list(dict.fromkeys(key for r in rows for key in r))
    table = StringIO(newline='')
    w = csv.DictWriter(table, fieldnames=columns, lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return frozen(name, table.getvalue().encode('ascii'))


def observations(quotes, i):
    return {
        s: [bars[i-1-24*k].close for k in range(30)]
        for s, bars in quotes.items()
        if all(h in bars for h in range(i-697, i))
    }


def decide(eligible):
    weekly = {s for s,c in eligible.items() if c[0] > c[7]}
    detail = dict(eligible=len(eligible), weekly=len(weekly))
    if len(eligible) < 4:
        return dict(reason='too_few', **detail)
    if len(weekly)*2 <= len(eligible):
        return dict(reason='breadth', **detail)
    change = {s:c[0]/c[1] for s,c in eligible.items()}
    series = {s:[c[k]/c[k+1]-1 for k in range(1,29)] for s,c in eligible.items()}
    partners = {s:[] for s in eligible}
    for x,y in combinations(eligible,2):
        try:
            rho = statistics.correlation(series[x], series[y])
        except statistics.StatisticsError:
            continue
        if rho > 0:
            partners[x].append((-rho,y))
            partners[y].append((-rho,x))
    candidates = []
    for x in weekly:
        if change[x] >= 1 or not partners[x]:
            continue
        negative_rho, y = min(partners[x])
        ratio = change[y] / change[x]
        if int(620_000*ratio*0.995**2) > 632_400:
            candidates.append((-ratio, x, y, -negative_rho))
    if not candidates:
        return dict(reason='no_candidate', **detail)
    decline, pick, peer, rho = min(candidates)
    worst = min((r,s) for s,r in change.items())[1]
    return dict(reason='signal', laggard=pick, peer=peer, worst=worst, catchup=-decline, corr=rho, **detail)


def schedule(quotes, start, end):
    lock = -1
    for t in range(start, end, 24):
        if t + 97 >= end:
            reason = dict(reason='too_late')
        elif t <= lock:
            reason = dict(reason='locked')
        else:
            reason = decide(observations(quotes, t))
            if reason['reason'] == 'signal':
                lock = t + 97
        yield dict(decision=t*3600, **reason)


def exact(x):
    return Fraction(str(x))


def best_effect(values):
    return max([0, *values])


def lot(bars, opening, deadline, cost, protected):
    """Order of operations in one lot. Cash is charged in integer millionths."""
    bps, fixed = COST[cost]
    row = dict(entry=opening*3600, due=deadline*3600)
    if opening not in bars:
        return dict(row, status='entry_missing')
    pin = exact(bars[opening].open)
    trigger = pin * Fraction(17,20)
    row.update(paid=PRINCIPAL+fixed, buy_price=str(pin))
    for h in range(opening, deadline+1):
        if h not in bars:
            return dict(row, status='unresolved', missing=h*3600)
        if h == deadline:
            pout, status = exact(bars[h].open), 'due'
        elif protected and exact(bars[h].low) <= trigger:
            pout = min(exact(bars[h].open),trigger)
            status = 'gap' if pout < trigger else 'stop'
        else:
            continue
        unrounded = PRINCIPAL * pout / pin
        gross = int(unrounded) - PRINCIPAL
        credit = int(unrounded * Fraction(10_000-bps,10_000)**2) - fixed
        net = credit - row['paid']
        return dict(row, status=status, exit=h*3600, sell_price=str(pout), credited=credit,
                    gross=gross, net=net, friction=gross-net)
    raise RuntimeError('Lot missing terminal state')


def account(quotes, calls, group, period, cost, side):
    cash = high = INITIAL
    decline = 0
    fixed = COST[cost][1]
    by_asset, by_month = Counter(), Counter()
    events, sales = [], []
    count_disjoint, last_h = 0, -1
    identity = dict(group=group, period=period, cost=cost, side=side)
    for call in calls:
        i, s = call['decision']//3600, call[side]
        item = dict(**identity, decision=i*3600, symbol=s, cash_before=cash)
        if PRINCIPAL+2*fixed > min(820_000, cash // 10):
            item.update(status='too_poor', cash_after=cash)
        else:
            item.update(lot(quotes[s], i+1, i+97, cost, True))
            cash += item.get('credited', 0) - item.get('paid',0)
            item.update(cash_after=cash)
        events.append(item)
        if item['status'] == 'unresolved':
            break
        if 'exit' in item:
            sales.append(item)
            by_asset[s] += item['net']
            by_month[month(item['exit']//3600)] += item['net']
            high = max(high,cash)
            decline = max(decline,high-cash)
            if i-697 > last_h:
                count_disjoint += 1
                last_h = item['exit']//3600
    counts = Counter(r['status'] for r in events)
    totals = {key:sum(r[key] for r in sales) for key in ('gross','net','friction','paid','credited')}
    assert totals['net'] == totals['gross'] - totals['friction'] == totals['credited'] - totals['paid']
    assert cash == INITIAL+totals['net']-counts['unresolved']*(PRINCIPAL+fixed)
    closed = totals['net']
    result = dict(**identity, **totals, signals=len(calls), attempted=len(events), post_halt=len(calls)-len(events),
                  missing_entries=counts['entry_missing'], missing_exits=counts['unresolved'], denied=counts['too_poor'],
                  closed=len(sales), stops=counts['stop']+counts['gap'], gap_stops=counts['gap'],
                  winners=sum(r['net'] > 0 for r in sales), unique_assets=len(by_asset), disjoint=count_disjoint,
                  cash=cash, terminal=None if counts['unresolved'] else cash, drawdown=decline,
                  without_best=closed-best_effect(r['net'] for r in sales),
                  without_asset=closed-best_effect(by_asset.values()),
                  without_month=closed-best_effect(by_month.values()))
    return events, result


def run():
    days, events, ledgers, holds, pairs = [], [], [], [], []
    for group,months in WINDOWS.items():
        quotes, _ = panel(group)
        sol = next(k for k in quotes if k.startswith('SOL'))
        a,b,c,d = map(hour,months)
        for period,(start,end) in {'full':(a,d), 'early':(a,b), 'validation':(b,c), 'later':(c,d)}.items():
            records = list(schedule(quotes,start,end))
            days.extend(dict(group=group, period=period, **r) for r in records)
            signals = [r for r in records if r['reason']=='signal']
            assert all(y['decision']-x['decision'] >= 120*3600 for x,y in zip(signals,signals[1:]))
            for cost in COST:
                info = dict(group=group,period=period,cost=cost)
                matched = {}
                for side in ['laggard','peer']:
                    entries, summary = account(quotes,signals,group,period,cost,side)
                    events.extend(entries)
                    ledgers.append(summary)
                    matched[side] = {r['decision']:r['net'] for r in entries if 'net' in r}
                    if side == 'laggard':
                        initial = next((r for r in entries if 'paid' in r),None)
                        if initial:
                            picked = initial['symbol']
                            trial = lot(quotes[picked],initial['entry']//3600,end-1,cost,False)
                            holds.append(dict(**info, benchmark='first',symbol=picked, **trial))
                        else:
                            holds.append(dict(**info, benchmark='first',status='unavailable'))
                        holds.append(dict(**info,benchmark='SOL',symbol=sol,**lot(quotes[sol],start+1,end-1,cost,False)))
                x,y = matched.values()
                delta = [x[t]-y[t] for t in x.keys() & y.keys()]
                counts = Counter(r['reason'] for r in records)
                pairs.append(dict(**info,midnights=len(records),too_late=counts['too_late'],locked=counts['locked'],
                                  too_few=counts['too_few'],breadth=counts['breadth'],no_candidate=counts['no_candidate'],
                                  signals=len(signals),different_from_worst=sum(r['worst']!=r['laggard'] for r in signals),
                                  matched=len(delta),unmatched_one=len(x.keys() ^ y.keys()),
                                  unmatched_both=len(signals)-len(x.keys() | y.keys()),
                                  paired_delta=sum(delta), without_best_pair=sum(delta)-best_effect(delta)))
    return {'midnights.csv':days, 'events.csv':events, 'accounts.csv':ledgers,
            'passive.csv':holds, 'paired.csv':pairs}


if __name__ == '__main__':
    assert sys.version_info[:2] == (3,12) and sys.flags.dont_write_bytecode
    fingerprint = audited_files()
    if sys.argv[1:] == ['seal']:
        seal = dict(fingerprint=fingerprint, timestamp=datetime.now(UTC).isoformat(), python=sys.version.split()[0])
        if (HERE/'Before.json').exists():
            assert json.loads((HERE/'Before.json').read_bytes())['fingerprint'] == fingerprint
        else:
            frozen('Before.json',as_json(seal))
    elif sys.argv[1:] == ['run']:
        proof = (HERE/'Before.json').read_bytes()
        assert json.loads(proof)['fingerprint'] == fingerprint
        datasets = run()
        hashes = {filename:dict(count=len(rows),sha=save_csv(filename,rows)) for filename,rows in datasets.items()}
        assert fingerprint == audited_files()
        print(frozen('After.json',as_json(dict(before=sha(proof),units=MONEY,clock='UTC epoch seconds',files=hashes))))
    else:
        raise SystemExit('Specify seal or run')
