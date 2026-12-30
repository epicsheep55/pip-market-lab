"""PIP-163. Derive offline chart checks directly from released ledgers."""
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
V, B, J, H = ('teams/vibe_cross/', 'teams/breezy_check/', 'jev_replay/', 'teams/beebots/')
CASH = 8_000_000
HASHES = {}
POINTS = {}


def require(check, name):
    if not check:
        raise ValueError(name)


def read(name, sha=None):
    data = (LAB / name).read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    require(sha is None or sha == actual, name + ' checksum')
    HASHES[name] = actual
    if name.endswith('.csv'):
        return list(csv.DictReader(data.decode('utf-8-sig').splitlines()))
    return json.loads(data)


def utc(t):
    return datetime.fromtimestamp(int(t), UTC).strftime('%Y-%m-%dT%H:%MZ')


def vibe():
    release = read(V + 'Release.json')['files']
    daily = read(V + 'Daily.csv', release['Daily.csv'])
    trades = read(V + 'Trades.csv', release['Trades.csv'])
    require((len(daily), len(trades)) == (4260, 30), 'BTC totals')
    report = {}
    for year, n in [(2024, 366), (2025, 365), (2026, 334)]:
        dates = [(date(year, 1, 1) + timedelta(days=i)).isoformat() for i in range(n)]
        case = report[str(year)] = dict(days=n, first=dates[0], last=dates[-1], series={})
        for rule, count in [('sma', 4), ('hold', 1)]:
            for cost in ['standard', 'stress']:
                label = rule + '_' + cost
                def select(row):
                    return row['year'] == str(year) and row['case'] == cost and row['rule'] == rule
                rows = list(filter(select, daily))
                fills = list(filter(select, trades))
                require([r['date'] for r in rows] == dates, label + ' dates')
                events = {r['exit_date']: int(r['net']) for r in fills}
                require(len(events) == len(fills) == count, label + ' sales')
                require([r['date'] for r in rows if r['exit'] != 'none'] == list(events), label + ' exit sequence')
                cash = CASH
                different = 0
                for row in rows:
                    cash += events.get(row['date'], 0)
                    require(int(row['settled']) == cash, label + ' settlement')
                    different += cash != int(row['equity'])
                require(cash == int(rows[-1]['equity']), label + ' last close')
                key = 'vibe/' + str(year) + '/' + label
                POINTS[key] = [[r['date'], int(r['equity']), int(r['settled'])] for r in rows]
                case['series'][label] = dict(sales=count, last=cash, marks_different_from_settled=different)
                signature = [(r['entry_date'], r['exit_date']) for r in fills]
                if cost == 'standard':
                    primary = signature
                    case[rule + '_exits'] = list(events)
                else:
                    require(primary == signature, label + ' same exposures')
    return report


def breezy():
    sha = read(B + 'Receipt.json')['sha256']
    calendar = read(B + 'Calendar.csv', sha['Calendar.csv'])
    sales = read(B + 'Sales.csv', sha['Sales.csv'])
    paths = read(B + 'Results.json', sha['Results.json'])['paths']
    strategy = next(r for r in paths if r['case'] == 'standard' and r['window'] == 'full')
    clock = Counter(int(r['decision']) for r in calendar)
    require(clock == {t: 2 for t in range(strategy['left_utc'], strategy['end_exclusive_utc'], 14400)}, '4h grid')
    warm = {r['decision'] for r in calendar if r['status'] == 'warmup'}
    eligible = {r['decision'] for r in calendar if r['qualified'] == '1'}
    require((len(clock), len(warm), len(eligible)) == (4380, 114, 1725), 'decision counts')
    variants = Counter((r['decision'], r['symbol'], r['entry'], r['sale']) for r in sales)
    require(len(variants) == 83 and set(variants.values()) == {4}, 'four versions per sale')
    rows = [r for r in sales if r['case'] == 'standard' and r['window'] == 'full']
    cash = gross = CASH
    last = 0
    points, intervals = [], []
    for r in rows:
        t, buy, exit_t = map(int, (r['decision'], r['entry'], r['sale']))
        require(r['decision'] in eligible and last < t and t + 3600 == buy < exit_t, 'one-hour purchase delay')
        require((exit_t - 3600) in clock and r['reason'] == 'trend', 'trend sale one hour after decision')
        require(int(r['stake']) == 620000, 'purchase size')
        cash += int(r['sale_credit']) - int(r['buy_debit'])
        gross += int(r['gross_pnl'])
        require(cash == int(r['cash']), 'sale balance')
        points.append([utc(exit_t), cash, gross])
        intervals.append((t - 1200 * 3600, exit_t))
        last = exit_t
    # DP for maximal non-overlap over inclusive lookback-through-exit intervals.
    independent = [0]
    for i, (start, _) in enumerate(intervals):
        previous = sum(end < start for _, end in intervals[:i])
        independent.append(max(independent[-1], 1 + independent[previous]))
    gaps = [((b - a) // 3600, utc(a), utc(b)) for (_, a), (_, b) in zip(intervals, intervals[1:])]
    require((len(points), independent[-1], cash, gross) == (83, 12, 7566990, 8288375), 'Breezy path')
    POINTS['breezy/full'] = points
    return dict(decisions=len(clock), warmup=len(warm), qualified=len(eligible), ledger_rows=len(sales),
                distinct_sales=len(variants), max_disjoint_lookback_through_exit=independent[-1],
                first_sale=points[0][0], last_sale=points[-1][0], min_sale_spacing_hours=min(gaps)[0],
                longest_spacing_hours_and_bounds=max(gaps), last_settled=cash, gross_same_sales=gross,
                held_first_terminal_only=CASH + strategy['controls']['first'])


def jev():
    result = read(J + 'Results.json')
    calendars = read(J + 'Calendar.json', result['calendar'])['periods']
    fills = read(J + 'Recorded.json', result['fills'])
    report = {}
    for calendar, runs, scored in zip(calendars, fills, result['periods'], strict=True):
        name, scheduled = calendar['half'], calendar['schedule']
        rows = runs['standard']
        require(name == scored['half'] and len(scheduled) == 456, 'Jev period')
        d0 = scheduled[0]['t'] // 86400
        require([r['t'] // 86400 for r in scheduled] == list(range(d0, d0 + 456)), 'one UTC decision per day')
        signature = [(r['t'], r['s']) for r in scheduled]
        for kind, path in runs.items():
            require([(r['t'], r['symbol']) for r in path] == signature[:len(path)], kind + ' calendar prefix')
        cash = gross = CASH
        points = []
        missing_peer = []
        for i, r in enumerate(rows, start=1):
            require(cash == r['before'] and 626200 <= cash // 10, '62-cent capacity')
            cash += r['net']
            gross += r['raw']
            require(cash == r['after'] and r['fixed'] == 6200, 'standard purchase')
            if r['peers_x5'] is None:
                missing_peer.append((i, utc(r['t'])))
            points.append([utc(r['t']), cash, gross])
        status = scored['accounts']['standard']
        stop = scheduled[len(rows)]
        require(utc(stop['t'])[:10] == status['blocked_on'], 'stop day')
        expect_unknown = [status['blocked_on'], stop['s']] in scored['missing_scheduled']
        require((cash >= 6262000) == expect_unknown, 'missing exit versus exhausted capacity')
        require(status['end_cash'] == (None if expect_unknown else cash), 'unknown or settled')
        require(status['status'] == ('unknown' if expect_unknown else 'size_limit'), 'stop reason')
        POINTS['jev/' + name] = points
        report[name] = dict(choices=len(scheduled), sales={k: len(v) for k, v in runs.items()},
                            last_standard_pick=points[-1][0], last_standard_settled=cash,
                            gross_same_sales=gross, stop_at=utc(stop['t']), stop_symbol=stop['s'],
                            stop_reason=status['status'], final=status['end_cash'],
                            peer_missing_sale_and_time=missing_peer,
                            later_schedule_excluding_stop=len(scheduled) - len(rows) - 1)
    require([len(POINTS['jev/' + k]) for k in ('early', 'late')] == [194, 202], 'standard path lengths')
    return report


def bees():
    sha = read(H + 'Sources.json')['csv']['sha256']
    rows = read(H + 'beebots-30-days-hourly.csv', sha)
    origin = datetime.fromisoformat(rows[0]['hour_utc'])
    segments, gaps = [[]], []
    prior = None
    for r in rows:
        t = datetime.fromisoformat(r['hour_utc'])
        h, seconds = divmod(int((t - origin).total_seconds()), 3600)
        require(seconds == 0 and (prior is None or h > prior), 'ordered hourly marks')
        if prior is not None and h - prior > 1:
            gaps.append(dict(from_hour=prior, to_hour=h, elapsed=h-prior, missing=h-prior-1,
                             previous=segments[-1][-1][1], resumed=r['hour_utc']))
            segments.append([])
        usd = Decimal(r['total_usd']) * 1_000_000
        require(int(usd) == usd, 'mark precision')
        segments[-1].append([h, r['hour_utc'], int(usd)])
        prior = h
    lengths = list(map(len, segments))
    require(lengths == [144, 478, 10] and prior == 720, 'three recorded runs')
    require([g['missing'] for g in gaps] == [14, 75], 'missing bars')
    require(len(rows) + sum(g['missing'] for g in gaps) == prior + 1, 'inclusive grid')
    POINTS['beebots/runs'] = segments
    return dict(first_mark=segments[0][0], last_mark=segments[-1][-1], observed=len(rows), slots=prior+1,
                runs=lengths, consecutive_hour_edges=len(rows)-len(segments), gaps=gaps)


def main():
    report = dict(vibe=vibe(), breezy=breezy(), jev=jev(), beebots=bees(),
                  units='UTC, USD millionths', inputs=HASHES, audit_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    payload = (json.dumps(report, indent=2, sort_keys=True) + '\n').encode('ascii')
    dest = HERE / 'Recount.json'
    if sys.argv[1:] == ['--seal']:
        with dest.open('xb') as f:
            f.write(payload)
    require(dest.read_bytes() == payload, 'frozen recount')
    if sys.argv[1:] == ['--points']:
        print(json.dumps(POINTS, separators=(',', ':')))
    else:
        print('Verified 12 daily paths, 83 distinct trend sales, 912 Jev choices and 3 BeeBots runs.')


if __name__ == '__main__':
    main()
