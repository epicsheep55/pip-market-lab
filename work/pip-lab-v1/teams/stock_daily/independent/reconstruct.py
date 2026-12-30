"""PIP-233 independent chronological reconstruction, entirely local and read only."""
from datetime import date
from decimal import Decimal as D
from fractions import Fraction as F
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
sys.path.insert(0, str(ROOT))
from days import need, year_dates, range_dates

CHOICE = ('XLB', 'XLE', 'XLF', 'XLI', 'XLK', 'XLP', 'XLU', 'XLV', 'XLY')
FEE = {'low': (F('0.35'), F('0.0001')), 'standard': (1, F('0.0005')), 'stress': (1, F('0.002'))}
INITIAL = F(40000)
ONE = F(1)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def day(s):
    d = date.fromisoformat(s)
    need(d.isoformat() == s, 'date syntax')
    return d


def num(s):
    need(bool(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?(?:[eE][-+]?[0-9]{1,3})?', s)) and len(s) <= 80, 'price syntax')
    d = D(s)
    need(d > 0 and -150 < d.adjusted() < 150, 'price bounds')
    return d


def table(data, stop):
    """Validate full history, return only the available prefix of dates and prices."""
    need(b'\x00' not in data and b'\r' not in data.replace(b'\r\n', b''), 'line endings')
    lines = data.decode('ascii').splitlines()
    need(len(lines) > 1, 'empty table')
    head, *symbols = lines[0].split(',')
    need(head == 'Date' and 'SPY' in symbols and sorted(set(symbols)) == symbols, 'symbol order')
    need(all(re.fullmatch('[A-Z][A-Z0-9.-]{0,16}', s) for s in symbols), 'symbol semantics')
    records = [line.split(',') for line in lines[1:]]
    need(all(len(r) == 1 + len(symbols) for r in records), 'row width')
    days = [day(r[0]) for r in records]
    need(days == range_dates(days[0], days[-1]), 'calendar drift')
    last = days.index(day(stop))
    column = {}
    for i, symbol in enumerate(symbols, 1):
        px = [num(r[i]) for r in records]
        # Only the final scan needs every company. Full-length history is required
        # for the one fund plus each breadth component.
        begin = 0 if symbol in CHOICE or symbol == 'SPY' else max(0, last - 252)
        column[symbol] = tuple(F(p) for p in px[begin:last + 1])
    return days[:last + 1], column


def change(p, lag):
    return 100 * (p[-1] - p[-lag - 1]) / p[-lag - 1] if len(p) > lag else None


def snapshot(cols):
    measures = []
    counts = defaultdict(int)
    ref = change(cols['SPY'], 63)
    for s, p in cols.items():
        m = len(p)
        momentum = change(p, 63)
        excess = momentum - ref if ref is not None else None
        maxprice = max(p[-252:]) if m >= 252 else None
        trendline = sum(p[-200:]) / 200 if m >= 200 else None
        above = p[-1] > trendline if trendline is not None else None
        measures.append(dict(ticker=s, close=p[-1], return_21_pct=change(p, 21), return_63_pct=momentum,
                             return_252_pct=change(p, 252),
                             drawdown_252_pct=100 * (p[-1] - maxprice) / maxprice if maxprice else None,
                             sma_200=trendline, above_sma_200=above, excess_63_pp=excess))
        if s != 'SPY':
            if above is not None:
                counts['eligible_200'] += 1
                counts['above_200'] += int(above)
            if excess is not None:
                counts['eligible_63'] += 1
                counts['positive_63'] += int(momentum > 0)
                counts['ahead_63'] += int(excess > 0)
    return measures, dict(counts)


def calendar(days, cols):
    """Month pairs indexed by exchange calendar, independent of price changes."""
    available = {d: i for i, d in enumerate(days)}
    sector_complete = not (set(CHOICE) - cols.keys())
    sessions = defaultdict(list)
    for y in range(days[0].year, days[-1].year + 1):
        for d in year_dates(y):
            sessions[d.strftime('%Y-%m')].append(d)
    months = list(sessions.items())
    matches = []
    for (_, first), (key, second) in zip(months, months[1:]):
        when, buyday = first[-2:]
        end = second[-1]
        signal = available.get(when, -1)
        if signal < 252 or end not in available:
            continue
        def above(s):
            # Exclude signal day then compare against the other 199 observations.
            return 199 * cols[s][signal] > sum(cols[s][signal-199:signal])
        trend = above('SPY')
        count = sum(above(s) for s in CHOICE) if sector_complete else None
        matches.append(dict(period=key, signal_date=when.isoformat(), start=buyday.isoformat(),
                            end=end.isoformat(), px=cols['SPY'][available[buyday]],
                            close=cols['SPY'][available[end]], trend=trend, count=count))
    return matches, sector_complete


def run(intervals, active, name, cost):
    """Partition into runs of consecutive SPY ownership. Determine a lot once per run."""
    flat, rate = FEE[cost]
    prior = INITIAL
    ledger = []
    n = 0
    while n < len(active):
        enabled = active[n]
        after = n + 1
        while after < len(active) and active[after] == enabled:
            after += 1
        cash_before = prior
        if enabled:
            need(cash_before > flat, 'unfunded')
            principal = (cash_before - flat) / (1 + rate)
            owned = principal / intervals[n]['px']
        else:
            principal = owned = F(0)
        for i in range(n, after):
            step = intervals[i]
            sold = enabled and i + 1 == after
            end_amount = owned * step['close']
            value = end_amount * (1 - rate) - flat if enabled else cash_before
            need(value >= 0, 'cannot sell')
            remaining = owned if enabled and not sold else F(0)
            fee = ((cash_before - principal) if enabled and i == n else F(0)) + (
                end_amount - value if sold else F(0))
            ledger.append(dict(strategy=name, cost=cost, period=step['period'], signal_date=step['signal_date'],
                               start=step['start'], end=step['end'], close=step['close'], active=enabled,
                               units=remaining, cash=F(0) if remaining else value,
                               net=value - prior, value=value, fees=fee, sold=sold,
                               realized=value - cash_before if sold else F(0)))
            prior = value
        n = after
    need(sum(row['realized'] for row in ledger) == prior - INITIAL, 'realized balance')
    need(sum(row['net'] for row in ledger) == prior - INITIAL, 'marked balance')
    return ledger


def periods(rows):
    spans = {}
    if not rows:
        return spans
    last = len(rows)
    tests = [('all', 0, last)]
    if last >= 12:
        tests += [('first', 0, 12), ('recent', last - 12, last)]
    if last > 12:
        tests.append(('next', 12, last))
    for label, i, j in tests:
        part = rows[i:j]
        opening = rows[i - 1]['value'] if i else INITIAL
        levels = [opening] + [r['value'] for r in part]
        peak = opening
        declines = []
        draw_pct = []
        for mark in levels:
            peak = max(peak, mark)
            declines.append(peak - mark)
            draw_pct.append(100 * (peak - mark) / peak)
        net = levels[-1] - opening
        spans[label] = dict(months=len(part), first=part[0]['period'], last=part[-1]['period'],
                            opening=opening, value=levels[-1], net=net, per_month=net / len(part),
                            gap=net - 4000 * len(part), gain_target=net >= 4000 * len(part),
                            sales=sum(r['sold'] for r in part), invested=sum(r['active'] for r in part),
                            gain_months=sum(r['net'] > 0 for r in part), loss_months=sum(r['net'] < 0 for r in part),
                            income_months=sum(r['net'] >= 4000 for r in part),
                            best=max(r['net'] for r in part), worst=min(r['net'] for r in part),
                            peak_loss=max(declines), peak_pct=max(draw_pct),
                            fees=sum(r['fees'] for r in part), realized=sum(r['realized'] for r in part))
    spans['rolling'] = [dict(last=rows[i - 1]['period'],
                             net=rows[i - 1]['value'] - (rows[i - 13]['value'] if i > 12 else INITIAL))
                        for i in range(12, last + 1)]
    return spans


def score(days, cols):
    ticks, counts = snapshot(cols)
    intervals, sectors = calendar(days, cols)
    choices = dict(trend=[r['trend'] for r in intervals],
                   passive=[True] * len(intervals), cash=[False] * len(intervals))
    if sectors:
        choices['breadth'] = [s['trend'] and s['count'] >= 5 for s in intervals]
    reports = {}
    outcomes = []
    omissions = {}
    for cost in FEE:
        for mode, flags in choices.items():
            rows = run(intervals, flags, mode, cost)
            reports[cost + '/' + mode] = periods(rows)
            outcomes.extend(rows)
            if rows and mode == 'breadth':
                top = max(range(len(rows)), key=lambda i: rows[i]['net'])
                if rows[top]['net'] > 0:
                    revised = flags[:]
                    revised[top] = False
                    omissions[cost] = rows[top]['period']
                    omitted = run(intervals, revised, 'omit_best', cost)
                    reports[cost + '/omit_best'] = periods(omitted)
                    outcomes.extend(omitted)
    return dict(as_of=days[-1].isoformat(), sessions=len(days), instruments=ticks, counts=counts,
                missing=sorted(set(CHOICE) - cols.keys()), months=outcomes,
                intervals=intervals, summary=reports, omitted=omissions)


def words(f):
    need(isinstance(f, F), 'unexpected type')
    places = 10 ** 12
    n = round(f * places)
    return ('-' if n < 0 else '') + str(abs(n) // places) + '.' + str(abs(n) % places).zfill(12)


def encode(obj):
    return (json.dumps(obj, default=words, ensure_ascii=True, sort_keys=True, separators=(',', ':'),
                       allow_nan=False) + '\n').encode('ascii')


def save(path, data):
    need(path.resolve() == path and path.parent == ROOT, 'target')
    if path.exists():
        need(path.read_bytes() == data, 'output changed')
    else:
        with path.open('xb') as stream:
            stream.write(data)
    return digest(data)


def official(path, pin, cutoff):
    actual = Path(path).absolute()
    allowed = (LAB / 'multi_asset', ROOT)
    need(actual.resolve() == actual and any(actual.is_relative_to(w) for w in allowed)
         and actual.suffix == '.csv' and actual.is_file() and actual.stat().st_size <= 160_000_000, 'source path')
    b = actual.read_bytes()
    need(digest(b) == pin and re.fullmatch('[0-9a-f]{64}', pin), 'price digest')
    result = score(*table(b, cutoff))
    result['source'] = pin
    return result
