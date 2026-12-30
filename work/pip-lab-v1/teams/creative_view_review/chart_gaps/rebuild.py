"""PIP-176. Revalue UTC closes from the archived prices and the dated sale ledger.

The original simulator is never imported. Use --points for a JSON chart comparison.
"""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / 'three_places'
CASH = 8_000_000
WINDOWS = {'early': ('2020-01-01', '2023-12-31'), 'later': ('2024-01-01', '2026-11-30')}
INPUTS = {}
POINTS = {}


def verify(condition, message):
    if not condition:
        raise ValueError(message)


def read(name, digest=None):
    data = (SOURCE / name).read_bytes()
    INPUTS[name] = hashlib.sha256(data).hexdigest()
    verify(digest is None or INPUTS[name] == digest, name + ' checksum')
    if name.endswith('.csv'):
        return list(csv.DictReader(data.decode('utf-8-sig').splitlines()))
    return json.loads(data)


def calendar(start, end):
    lo, hi = date.fromisoformat(start), date.fromisoformat(end)
    return [(lo + timedelta(days=i)).isoformat() for i in range((hi-lo).days + 1)]


def index(rows):
    groups = defaultdict(list)
    for row in rows:
        if not row['excluded']:
            groups[(row['window'], row['cost'], row['mode'])].append(row)
    return groups


def prices():
    source = read('Source.json')['sources']
    panel = {}
    dates = calendar('2019-11-01', '2026-11-30')
    for path, digest in source.items():
        if not path.startswith('prices/'):
            continue
        rows = read(path, digest)
        verify([r['date'] for r in rows] == dates, path + ' calendar')
        panel[Path(path).stem] = {r['date']: tuple(int(Decimal(r[f]) * 10**8) for f in ('open','low','close')) for r in rows}
    verify(len(panel) == 12, 'market panel size')
    return panel


def review(key, acct, days, sales, declines, reviews, market):
    window, cost, mode = key
    label = '/'.join(key)
    schedule = calendar(*WINDOWS[window])
    comparable = mode in ('Keep', 'Replace', 'Reset')
    fee, rate = {'standard': (6200, 998), 'stress': (12400, 995)}[cost]
    stake = 1860000 if mode == 'BTC' else 620000
    debit = stake + fee
    verify([r['date'] for r in days] == schedule, label + ' calendar')
    mondays = [s for s in schedule[:-6] if date.fromisoformat(s).weekday() == 0]
    verify([r['date'] for r in reviews] == (mondays if comparable else []), label + ' Mondays')
    verify((len(sales), len(declines), acct['missing']) == (acct['sales'], acct['rejected'], 0), label + ' counts')
    cash_flow, profit, closes, requests = (Counter() for _ in range(4))
    living = defaultdict(dict)
    during = defaultdict(set)
    excluded_at_open = ('rank', 'gap', 'reset')
    for i, s in enumerate(sales, 1):
        ticker, start, end, reason = (s[k] for k in ('ticker', 'entry', 'exit', 'reason'))
        bars = market[ticker]
        buy = bars[start][0]
        verify(start in mondays and start <= end and int(s['sequence']) == i, label + ' sale order')
        verify(int(s['stake']) == stake and int(s['fixed']) == fee, label + ' reserve')
        if reason == 'stop':
            verify(bars[end][1]*100 <= 85*buy < bars[end][0]*100, label + ' stopped price')
            numerator, denominator = 85, 100
        else:
            numerator, denominator = (bars[end][2] if reason == 'end' else bars[end][0]), buy
        credit = stake * numerator * rate**2 // (denominator * 10**6)
        verify((credit, credit-debit) == (int(s['credit']), int(s['net'])), label + ' credited sale')
        cash_flow[start] -= debit
        cash_flow[end] += credit
        profit[end] += credit-debit
        closes[end] += 1
        for d in calendar(start, end):
            if d == end and reason in excluded_at_open:
                continue
            verify(ticker not in during[d], label + ' overlapping same ticker')
            during[d].add(ticker)
            if d != end:
                living[d][ticker] = stake * bars[d][2] * rate**2 // (buy * 10**6)
    for row in reviews:
        d = row['date']
        monday = date.fromisoformat(d)
        close = (monday - timedelta(days=2)).isoformat()
        prior = (monday - timedelta(days=30)).isoformat()
        ratios = {k: Fraction(b[close][2], b[prior][2]) for k,b in market.items()}
        ranked = sorted((k for k in ratios if ratios[k] > 1), key=lambda k: (-ratios[k], k))
        verify(row['known_close'] == close and row['top3'].split() == ranked[:3] and int(row['positive']) == len(ranked),
               label + ' weekly cutoff')
        verify(row['open_after'].split() == sorted(during[d]), label + ' after Monday open')
    for r in declines:
        d = r['date']
        requests[d] += 1
        verify(d in mondays and int(r['free']) >= debit and int(r['required']) == debit and
               int(r['settled'])//10 == int(r['limit']) < debit, label + ' blocked ticket')
    free = settled = high = CASH
    high_day = origin = trough = schedule[0]
    largest = Fraction(0)
    peak_dollars = CASH
    curve = POINTS[label] = []
    for d, saved in zip(schedule, days, strict=True):
        free += cash_flow[d]
        settled += profit[d]
        count = len(living[d])
        value = free + sum(living[d].values())
        verify(count <= 3 and free >= 0 and free + count*debit == settled, label + ' accounting ' + d)
        if value >= high:
            high, high_day = value, d
        drop = high - value
        if Fraction(drop, high) > largest:
            largest, origin, trough, peak_dollars = Fraction(drop, high), high_day, d, high
        check = tuple(int(saved[f]) for f in ('cash','settled','equity','positions','high','draw'))
        verify((free, settled, value, count, high, drop) == check, label + ' daily mark ' + d)
        curve.append([d, value, settled, free, count, high, drop, closes[d], requests[d]])
    recovered = next((p[0] for p in curve if p[0] > trough and p[1] >= peak_dollars), None) if largest else None
    stats = dict(peak=high, from_peak=origin, trough=trough, recovery=recovered, drawdown_pct=round(float(100*largest), 9),
                 worst_usd_micro=max(p[6] for p in curve), held_days=sum(bool(v) for v in during.values()),
                 lot_days=sum(map(len,during.values())), max_positions=max(map(len,during.values()),default=0),
                 final=free, net=free-CASH)
    for k, value in stats.items():
        verify(acct[k] == value, label + ' ' + k)
    verify(free == settled == curve[-1][1] and not living[schedule[-1]], label + ' final settlement')
    stats.update(days=len(days), sales=len(sales), same_day_sales=sum(s['entry']==s['exit'] for s in sales),
                 sale_days=len(closes), last_sale=max(closes,default=None), requests_blocked=len(declines),
                 blocked_mondays=len(requests), first_denial=min(requests,default=None), last_denial=max(requests,default=None),
                 distinct_from_settled=sum(p[1]!=p[2] for p in curve), end_of_day_lot_days=sum(p[4] for p in curve),
                 peak_for_drawdown=peak_dollars, first_close=curve[0], last_close=curve[-1],
                 max_mark_vs_settled=max(curve,key=lambda p:abs(p[1]-p[2])),
                 drawdown_low=next(p for p in curve if p[0]==trough))
    if declines:
        stats['minimum_settled'] = 10*debit
        stats['first_denied_names'] = [r['ticker'] for r in declines if r['date']==min(requests)]
    return stats


def run():
    receipt = read('Computed.json')
    verify(receipt == read('Match.json')['operator'], 'frozen research inputs')
    market = prices()
    tables = [index(read(n, receipt[n])) for n in ['Accounts.json','Daily.csv','Sales.csv','Declined.csv','Decisions.csv']]
    accounts, days, trades, blocked, votes = tables
    report = {}
    for key, rows in accounts.items():
        verify(len(rows) == 1, 'duplicate account')
        report['/'.join(key)] = review(key, rows[0], days[key], trades[key], blocked[key], votes[key], market)
    verify(len(report) == 24 and sum(len(x) for x in POINTS.values()) == 30312, 'main paths')
    return dict(paths=report, inputs=INPUTS, columns='UTC date, equity, settled, free, closing lots, running high, dollar decline, sales, denials',
                units='millionths of USD, counts and dates', script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


if __name__ == '__main__':
    summary = run()
    data = (json.dumps(summary, indent=2, sort_keys=True) + '\n').encode()
    dest = HERE / 'Rebuilt.json'
    if sys.argv[1:] == ['--seal']:
        with dest.open('xb') as out:
            out.write(data)
    verify(data == dest.read_bytes(), 'changed receipt')
    if sys.argv[1:] == ['--points']:
        print(json.dumps(POINTS, separators=(',', ':')))
    else:
        print('24 paths, 30,312 closes and 12 public price histories verified.')
