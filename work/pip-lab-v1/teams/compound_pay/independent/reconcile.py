"""PIP-245. Standalone historical cost-basis ledger using 34-digit decimals."""
import csv
import datetime
import hashlib
import itertools
import json
import sys
from collections import defaultdict, Counter
from decimal import Decimal as D, getcontext, ROUND_FLOOR
from pathlib import Path

getcontext().prec = 34
HERE = Path(__file__).resolve().parent
INPUT = HERE.parents[2] / 'multi_asset'
PANEL = INPUT / 'Adjusted.csv'
SIGNALS = INPUT / 'results' / 'Targets.csv'
REFERENCE = INPUT / 'results' / 'Months.csv'
LEDGER = HERE.parent / 'Months.csv'
SEALS = {
    PANEL: '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58',
    SIGNALS: '41dd998e63966a6ff4919bbc06dafce543c42768fb93787878133347529de6be',
    HERE.parent / 'Plan.md': '841f8300884f0d04f87f1c973ad6e8b9fee2a2c125a7ed7dcdf43ef02f5d250e',
    REFERENCE: '2f82ec430d1dfe687d6a0dc44aab4047151c79c7cc25fdb2b6e972624a30545b',
}
SIX = {'index_trend', 'ai_growth', 'sectors_us', 'world_rotation',
       'multi_stability', 'defensive_companies'}
BASE, MONTHLY, ZERO, UNIT = D(40000), D(4000), D(0), D(1)
STATIC = {
    'cash': {}, 'spy': {'SPY': UNIT}, 'qqq': {'QQQ': UNIT},
    'fixed_ai': {'SPY': D('.8'), 'NVDA': D('.1'), 'GOOGL': D('.1')},
    'fixed_no_nvda': {'SPY': D('.8'), 'GOOGL': D('.1')},
}
SCHEDULE = {
    'lower': (D('.35'), D('.0001'), ZERO),
    'standard': (UNIT, D('.0005'), ZERO),
    'stress': (UNIT, D('.002'), D('.002')),
}


def verify(ok, context):
    if not ok:
        raise ValueError(context)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(path):
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def history():
    verify(sys.version_info[:2] == (3, 12), 'Use Python 3.12')
    for path, expected in SEALS.items():
        verify(digest(path) == expected, 'source changed ' + path.name)

    calendars = defaultdict(list)
    observed = []
    for row in records(PANEL):
        date = row.pop('Date')
        verify(datetime.date.fromisoformat(date).weekday() < 5, 'weekend')
        prices = {s: D(p) for s, p in row.items()}
        verify(len(prices) == 24 and all(p.is_finite() and p > 0 for p in prices.values()), date)
        observed.append(date)
        if '2016-01' <= date[:7] <= '2026-06':
            calendars[date[:7]].append((date, prices))
    verify(observed == sorted(set(observed)) and len(observed) == 2902, 'calendar')
    verify((observed[0], observed[-1]) == ('2014-12-31', '2026-07-17'), 'coverage')
    verify(len(calendars) == 126 and all(len(v) >= 16 for v in calendars.values()), 'months')

    # Recover each member's integer basis-point contribution before dividing by six.
    targets, votes = {}, defaultdict(Counter)
    for row in records(SIGNALS):
        name, month, sym, weight = (row[k] for k in ('strategy', 'month', 'symbol', 'weight'))
        w = D(weight)
        key = name, month, sym
        verify(key not in targets and month in calendars and 0 < w <= 1, key)
        targets[key] = w
        if name in SIX:
            bits = w * 10000
            verify(bits == int(bits), 'noninteger basis points')
            votes[month][sym] += int(bits)
    vectors = {}
    for month in calendars:
        avg = {symbol: D(n) / 60000 for symbol, n in votes[month].items()}
        verify(sum(avg.values()) <= 1 + D('1e-30'), 'overallocated')
        vectors[month] = {**STATIC, 'blend': avg}
        for name in ('spy', 'qqq', 'fixed_ai', 'blend'):
            check = vectors[month][name]
            for sym in prices:
                verify(abs(check.get(sym, ZERO) - targets.get((name, month, sym), ZERO))
                       <= D('1e-16'), (month, name, sym))
    return calendars, vectors


def cents(x):
    return ((max(x, ZERO) * 100 + D('.0000001')).to_integral_value(rounding=ROUND_FLOOR)) / 100


def sell_list(values, weights, bank, request, sell_rate, ticket):
    tol = D('0.000001')
    target = bank + sum(values.values()) - request
    orders = {}
    for sym, marked in values.items():
        excess = marked - target * weights.get(sym, ZERO)
        if not weights.get(sym):
            orders[sym] = marked
        elif excess >= 25:
            orders[sym] = excess

    def deficit():
        return request - bank - sum(v * sell_rate - ticket for v in orders.values())

    priority = sorted(values, key=lambda k: (k not in orders, orders.get(k, ZERO) - values[k], k))
    for sym in priority:
        owed = deficit()
        if owed <= tol:
            break
        already = orders.get(sym, ZERO)
        free = values[sym] - already
        if free > tol:
            need = owed / sell_rate if already else max(D(25), (owed + ticket) / sell_rate)
            orders[sym] = already + min(free, need)
    return {s: (values[s] if values[s] - amount <= tol else amount) for s, amount in orders.items()}


def buy_list(values, weights, bank, request, buy_rate, ticket):
    ready = max(ZERO, bank - request)
    value = ready + sum(values.values())
    asks = {s: w * value - values.get(s, ZERO) for s, w in weights.items()}
    asks = {s: x for s, x in asks.items() if x >= 25}
    budget = ready - len(asks) * ticket
    if not asks or budget <= 0:
        return {}
    fraction = min(UNIT, budget / (buy_rate * sum(asks.values())))
    return {s: x * fraction for s, x in asks.items()}


class Draw:
    def __init__(self):
        self.high = BASE
        self.dd = ZERO
        self.trough = self.recovery = ''
        self.ref = BASE

    def close(self, date, value):
        self.high = max(self.high, value)
        gap = (self.high - value) / self.high
        if gap > self.dd + D('1e-24'):
            self.dd = gap
            self.trough, self.recovery = date, ''
            self.ref = self.high
        elif self.trough and not self.recovery and value >= self.ref:
            self.recovery = date


def simulate(calendars, vectors, start, strategy, cost, mode):
    """Never import the original code. Positions carried in dollars using daily return ratios."""
    ticket, r, h = SCHEDULE[cost]
    ask, bid = (1+h) * (1+r), (1-h) * (1-r)
    floor = 2 * BASE if mode == 'delayed' else BASE
    on = mode == 'immediate'
    bank, accrued, sold_profit, paid_total = BASE, ZERO, ZERO, ZERO
    positions, capital, previous = {}, {}, {}
    wealth_dd, account_dd = Draw(), Draw()
    opening = BASE
    count, gains = Counter(), []
    result = []
    activation, first_pay, first_full = '', '', ''
    trough_active = None
    flag = D('1e-21')
    for month, block in calendars.items():
        if month < start:
            continue
        weights = vectors[month][strategy]
        request = min(MONTHLY, cents(opening - floor)) if on else ZERO
        paid, fees, volume = ZERO, ZERO, ZERO
        pay_date, trade_counts = '', Counter()
        if on:
            count['eligible'] += 1
        for n, (date, quote) in enumerate(block, 1):
            for s in positions:
                positions[s] *= quote[s] / previous[s]
            previous = quote
            if n == 1:
                sales = sell_list(positions, weights, bank, request, bid, ticket)
                for s, amount in sales.items():
                    verify(positions[s] >= amount > ZERO, (date, 'invalid sale', s))
                    verify(amount >= 25 or amount == positions[s], (date, 'tiny sale', s))
                    retired = capital[s] * (amount / positions[s])
                    proceeds = amount * bid - ticket
                    accrued += proceeds
                    sold_profit += proceeds - retired
                    capital[s] -= retired
                    positions[s] -= amount
                    if positions[s] == 0:
                        del capital[s], positions[s]
                        trade_counts['closures'] += 1
                    fees += ticket + amount * (1-h) * r
                    volume += amount
                    trade_counts['sales'] += 1
            if n == 4:
                bank += accrued
                accrued = ZERO
            if n == (4 if sales else 1):
                verify(accrued == ZERO, 'used receivable before settlement')
                purchases = buy_list(positions, weights, bank, request, ask, ticket)
                for s, amount in purchases.items():
                    bank -= amount * ask + ticket
                    positions[s] = positions.get(s, ZERO) + amount
                    capital[s] = capital.get(s, ZERO) + amount * ask + ticket
                    fees += ticket + amount * (1+h) * r
                    volume += amount
                    trade_counts['buys'] += 1
            verify(bank >= -flag and bank + accrued >= -flag, (date, 'cash shortfall'))
            if abs(bank) < flag:
                bank = ZERO
            net_open = sum((bid * x - ticket for x in positions.values()), ZERO)
            if n == 4:
                paid = cents(min(request, bank, bank + net_open - floor))
                bank -= paid
                paid_total += paid
                if paid:
                    verify(on and bank + net_open >= floor - D('1e-9') and accrued == 0, date)
                    pay_date = date
                    if not first_pay:
                        first_pay = date
                    if not first_full and paid == MONTHLY:
                        first_full = date
            net = bank + accrued + net_open
            wealth_dd.close(date, net + paid_total)
            account_dd.close(date, net)
            adjusted = net_open - sum(capital.values(), ZERO)
            verify(abs(net + paid_total - BASE - sold_profit - adjusted) < flag, (date, 'identity'))
            if on:
                trough_active = net if trough_active is None else min(net, trough_active)
                if net + D('1e-6') < floor:
                    count['below_days'] += 1
            count['days'] += 1
        verify(accrued == 0 and bank >= -flag, 'unsettled')
        gains.append(net + paid - opening)
        result.append(dict(start=start, strategy=strategy, cost=cost, mode=mode, month=month,
                           opening=opening, closing=net, gain=gains[-1], eligible=int(on), request=request,
                           paid=paid, pay_date=pay_date, drawdown=wealth_dd.dd, balance_drawdown=account_dd.dd,
                           cash=bank, realized=sold_profit, open_gain=adjusted, basis=sum(capital.values(), ZERO),
                           reserve=sum(positions.values(), ZERO)-net_open, positions=len(positions), fees=fees,
                           slippage=h*volume, turnover=volume, buys=trade_counts['buys'], sales=trade_counts['sales'],
                           closures=trade_counts['closures']))
        if mode == 'delayed' and not on and net >= 4 * BASE:
            activation = date
            on = True
        opening = net
    verify(abs(sum(gains) - net - paid_total + BASE) < flag, 'path identity')
    runs = [len(list(rows)) for fully, rows in itertools.groupby(result, lambda x: x['paid'] == MONTHLY) if fully]
    summary = dict(first_pay=first_pay, first_full=first_full, trigger=activation, eligible=count['eligible'],
                   months=len(result), active_low=trough_active, below_days=count['below_days'],
                   full=sum(runs), streak=max(runs, default=0), adjacent=sum(max(0, n - 1) for n in runs),
                   partial=sum(0 < x['paid'] < MONTHLY for x in result), paid=paid_total, closing=net,
                   shortfall=count['eligible']*MONTHLY-paid_total, total_gain=sum(gains), year_1=sum(gains[:12]),
                   loss_months=sum(x < 0 for x in gains), worst=min(gains),
                   econ_drawdown=wealth_dd.dd, econ_trough=wealth_dd.trough, econ_recovery=wealth_dd.recovery,
                   balance_drawdown=account_dd.dd, balance_trough=account_dd.trough, balance_recovery=account_dd.recovery,
                   realized=sold_profit, open_gain=adjusted, above_realized=max(ZERO, paid_total - max(ZERO, sold_profit)),
                   days=count['days'])
    active = [x for x in result if x['eligible']]
    summary.update(eligible_gains=sum((x['gain'] for x in active), ZERO) if active else None,
                   eligible_gain_hits=sum(x['gain'] >= MONTHLY for x in active) if active else None,
                   eligible_loss_months=sum(x['gain'] < ZERO for x in active) if active else None,
                   eligible_open=active[0]['opening'] if active else None,
                   full_period_shortfall=len(result)*MONTHLY - paid_total,
                   eligible_shortfall=summary.pop('shortfall') if active else None)
    summary.pop('shortfall', None)
    return result, summary


def counterexamples():
    """Illustrate counterexamples outside the historical data without changing the protocol."""
    check = []
    for symbol, expected in [('P', D(25)), ('Q', D(20))]:
        pos = D(10000) if symbol == 'P' else D(20)
        sales = sell_list({symbol: pos}, {symbol: UNIT}, ZERO, D('.01'), D('.9995'), UNIT)
        verify(sales[symbol] == expected, 'small partial/full distinction')
        check.append('minimum partial' if symbol == 'P' else 'smaller complete exit')
    for value, expected in [(100, 'blocked'), (200, 'partial'), (500, 'full')]:
        toy, signals = {}, {}
        for m, start, end in [('2016-01',100,500), ('2016-02',500,value)]:
            toy[m] = [(m + '-' + str(k+1).zfill(2), {'SPY': D(v)}) for k, v in enumerate((start,start,start,end))]
            signals[m] = {'spy': STATIC['spy']}
        rows, summary = simulate(toy, signals, '2016-01', 'spy', 'standard', 'delayed')
        verify(not rows[0]['eligible'] and rows[1]['request'] == MONTHLY and rows[1]['sales'] == 1, 'too early')
        paid = rows[1]['paid']
        kind = 'blocked' if not paid else ('full' if paid == MONTHLY else 'partial')
        verify(kind == expected and (not paid or rows[1]['pay_date'] == '2016-02-04'), 'settlement guard')
        check.append('three sessions after sale, ' + expected)
    verify(cents(D('3999.99999')) == D('3999.99') and cents(D('-1')) == ZERO, 'rounding up')
    check.append('cents floor')
    return check


KEY = ('start','strategy','cost','mode','month')


def row_id(row):
    return tuple(row[k] for k in KEY)


def produce():
    inputs, vectors = history()
    checks = counterexamples()
    expected, aggregate = {}, {}
    states = itertools.product(('2016-01','2021-01'), sorted(vectors['2016-01']),
                               sorted(SCHEDULE), ('retain','immediate','delayed'))
    for ident in states:
        rows, summary = simulate(inputs, vectors, *ident)
        aggregate[' '.join(ident)] = summary
        for row in rows:
            ident_month = row_id(row)
            verify(ident_month not in expected, ident_month)
            expected[ident_month] = row
    verify(len(aggregate) == 108 and len(expected) == 10368, 'coverage')
    ref_errors = []
    for row in records(REFERENCE):
        if row['cost'] == 'stress' or row['mode'] != 'retain':
            continue
        key = ('2016-01', row['strategy'], row['cost'], 'retain', row['month'])
        if key not in expected:
            continue
        ref_errors.append(abs(expected[key]['closing'] - D(row['closing'])))
    verify(len(ref_errors) == 1260 and max(ref_errors) < D('.000001'), 'PIP-241 reference')
    details = dict(paths=len(aggregate), months=len(expected), synthetic=checks,
                   evaluated_daily_wealth_identities=sum(q['days'] for q in aggregate.values()),
                   pip241_common_retain_months=len(ref_errors), pip241_max_difference=max(ref_errors),
                   rechecked_blend_months=len(vectors), independent_values_sha256=hashlib.sha256(
                       json.dumps(list(expected.values()), default=str, sort_keys=True).encode('ascii')).hexdigest())
    return expected, aggregate, details


def reconcile(expected):
    seen, errors, maximum, counts = set(), [], defaultdict(lambda: ZERO), Counter()
    for record in records(LEDGER):
        key = row_id(record)
        verify(key not in seen and key in expected, 'unexpected monthly key ' + str(key))
        seen.add(key)
        for name, value in expected[key].items():
            observed = record[name]
            counts[name] += 1
            if isinstance(value, D):
                diff = abs(value - D(observed))
                limit = (ZERO if name in ('paid','request') else
                         D('1e-11') if name in ('drawdown','balance_drawdown') else D('1e-6'))
                maximum[name] = max(maximum[name], diff)
                if diff <= limit:
                    continue
            elif observed == str(value):
                continue
            errors.append((key, name, value, observed))
    verify(seen == set(expected), 'missing months')
    return dict(compared=sum(counts.values()), counts=dict(counts), maxima=dict(maximum),
                disagreement_count=len(errors), first_disagreements=errors[:10], primary_sha256=digest(LEDGER))


def encode(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True, default=str, indent=2) + '\n').encode('ascii')


def write(path, data):
    if not path.exists():
        with path.open('xb') as f:
            f.write(data)
    verify(path.read_bytes() == data, 'changed evidence ' + path.name)


if __name__ == '__main__':
    expected, aggregates, details = produce()
    print(encode(details).decode())
    if sys.argv[1:] == ['--dry-run']:
        sys.exit()
    result = reconcile(expected)
    print(encode(result).decode())
    if result['disagreement_count']:
        write(HERE / ('Differences-' + result['primary_sha256'][:10] + '.json'), encode(result))
        raise ValueError('reconciliation discrepancy')
    write(HERE / 'Independent.json', encode(aggregates))
    summary = dict(**details, **result, source={p.relative_to(HERE.parents[2]).as_posix(): v for p,v in SEALS.items()},
                   code_sha256=digest(Path(__file__)), independent_sha256=digest(HERE / 'Independent.json'))
    write(HERE / 'Receipt.json', encode(summary))
