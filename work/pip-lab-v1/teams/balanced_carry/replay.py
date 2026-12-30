"""Offline checks and historical funding-only arithmetic for PIP-302."""
from calendar import monthrange
import csv
from datetime import date, datetime, UTC, timedelta
from decimal import Decimal as D, getcontext
import hashlib
import json
from math import prod
from pathlib import Path
from zipfile import ZipFile

getcontext().prec = 42
ROOT = Path(__file__).resolve().parent
LOCAL = ROOT.parent.parent / 'three_places'
MONTHS = [f'{y}-{m:02d}' for y in [2024, 2025] for m in range(1, 13)]
P = D(40000)
DUE = D(4000)
TESTS = [('ceiling', D(0)), ('signed', D(0)), ('base', D('.001')), ('stress', D('.003'))]
SPOT_HASH = 'c188c1e22632940df44c1698e2b2aa93021dcec2027bcdd70b9f7e4a62871bc2'
CREDIT = 'Binance Vision | https://data.binance.vision/ | CC BY-NC-SA 4.0 | Derived local historical calculations'


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def parse_month(ym, lines):
    y, m = map(int, ym.split('-'))
    grid0 = int(datetime(y, m, 1, tzinfo=UTC).timestamp()) * 1000
    reader = csv.reader(lines, strict=True)
    require(next(reader) == ['calc_time', 'funding_interval_hours', 'last_funding_rate'], 'fields')
    rates = []
    late = []
    for i, (ms, interval, value) in enumerate(reader):
        r = D(value)
        delay = int(ms) - (grid0 + i * 28800000)
        require(r.is_finite() and r > -2, 'rate')
        require(interval == '8', 'interval')
        require(abs(delay) <= 60000, 'gap, duplicate, wrong clock or order')
        rates.append(r)
        late.append(delay)
    require(len(rates) == 3 * monthrange(y, m)[1], 'count')
    return rates, max(map(abs, late))


def load():
    source = json.loads((ROOT / 'Source.json').read_text())
    require(source['script'] == digest(ROOT / 'collect.py'), 'collection changed')
    require(source['commit']['plan_sha256'] == digest(ROOT / 'Plan.md'), 'plan changed')
    require(source['commit'] == json.loads((ROOT / 'Precommit.json').read_text('utf-8-sig')), 'freeze')
    requests = source['requests']
    calendar, delay = {}, {}
    for i, ym in enumerate(MONTHS):
        name = f'BTCUSDT-fundingRate-{ym}.zip'
        pair = requests[2*i:2*i+2]
        if len(pair) != 2 or not pair[1].get('matches_archive'):
            break
        for record, filename in zip(pair, (name, name+'.CHECKSUM')):
            p = ROOT / 'archive' / filename
            require(record['file'] == filename and record['status'] == 200, 'request')
            require(record['sha256'] == digest(p) and record['size'] == p.stat().st_size, 'pin')
        archive = ROOT / 'archive' / name
        require(p.read_text().split() == [digest(archive), name], 'publisher hash')
        with ZipFile(archive) as z:
            member = archive.stem + '.csv'
            require(z.namelist() == [member] and z.getinfo(member).file_size < 100000, 'member')
            calendar[ym], delay[ym] = parse_month(ym, z.read(member).decode('ascii').splitlines())
    return calendar, delay


def spot_bars():
    file = LOCAL / 'prices' / 'BTC.csv'
    require(digest(file) == SPOT_HASH, 'spot pin')
    bars = {ym: [] for ym in MONTHS}
    expected = date(2024, 1, 1)
    with file.open('r', newline='') as f:
        reader = csv.reader(f)
        require(next(reader) == ['date','open','high','low','close'], 'spot fields')
        for day, *prices in reader:
            if day[:7] not in bars:
                continue
            require(day == str(expected), 'spot calendar')
            expected += timedelta(days=1)
            o, h, l, c = map(D, prices)
            require(all(x.is_finite() for x in (o,h,l,c)) and 0 < l <= min(o,c) <= max(o,c) <= h, 'spot prices')
            bars[day[:7]].append((o,h,l,c))
    require(expected == date(2026,1,1), 'spot incomplete')
    return bars


def factor(rates, fee, ceiling=False):
    return prod((1+(max(D(0),r) if ceiling else r)/2 for r in rates), start=D(1))/(1+2*fee)


def pay(balance, growth):
    after = balance * growth
    cash = max(D(0), min(DUE, after-P))
    return after-cash, cash


def as_number(v):
    if isinstance(v, D):
        return float(round(v, 12))
    raise TypeError(v)


def dump(path, data):
    (ROOT / path).write_text(json.dumps(data, indent=2, default=as_number, allow_nan=False)+'\n', encoding='utf-8')


def metrics(rows):
    top = max(rows, key=lambda row: row['gain'])
    bottom = min(rows, key=lambda row: row['gain'])
    return dict(months=len(rows), start=rows[0]['start'], end=rows[-1]['end'],
                pilot_end=rows[-1]['end']/5000, gain=rows[-1]['end']-rows[0]['start'],
                target_end=P+DUE*rows[-1]['number'],
                average_gain=(rows[-1]['end']-rows[0]['start'])/len(rows),
                best=top['month'], best_gain=top['gain'], worst=bottom['month'], worst_gain=bottom['gain'],
                losses=sum(x['gain'] < 0 for x in rows), hits=sum(x['gain'] >= DUE for x in rows),
                paid=sum(x['paid'] for x in rows), unpaid=len(rows)*DUE-sum(x['paid'] for x in rows),
                full_bills=sum(x['paid'] == DUE for x in rows), no_payment=sum(x['paid'] == 0 for x in rows),
                after_payment=rows[-1]['after_payment'], month_end_drawdown=min(x['drawdown'] for x in rows))


def path(rates, label, fee):
    bal = withdrawal = peak = P
    rows = []
    for i, (ym, seq) in enumerate(rates.items(), 1):
        growth = factor(seq, fee, label == 'ceiling')
        start = bal
        bal = start * growth
        peak = max(peak, bal)
        withdrawal_start = withdrawal
        withdrawal, paid = pay(withdrawal, growth)
        rows.append(dict(month=ym, number=i, factor=growth, start=start, initial_per_leg=start/(2+4*fee),
                         opening_cost_reserve=start*4*fee/(2+4*fee), gain=bal-start, end=bal,
                         pilot_end=bal/5000, drawdown=bal/peak-1, withdrawal_start=withdrawal_start,
                         paid=paid, after_payment=withdrawal, unpaid=DUE-paid))
    skip = max(rows, key=lambda x: x['factor'])
    stats = dict(fee_per_side=fee, observed=metrics(rows), skip_best=skip['month'],
                 without_best=bal / skip['factor'])
    for n in (12, 16, 24):
        if n <= len(rows):
            stats[f'month_{n}'] = metrics(rows[:n])
    if len(rows) == 24:
        stats['year_2'] = metrics(rows[12:])
    return rows, stats


def main():
    rates, delay = load()
    spot = spot_bars()
    ref = json.loads((LOCAL / 'Reference.json').read_text('utf-8-sig'))
    btc, = [x for x in ref['market'] if x['symbol'] == 'BTCUSDT']
    minimum, = [D(x['minNotional']) for x in btc['notional'] if x['applyMinToMarket']]
    flat = [v for seq in rates.values() for v in seq]
    summary = dict(credit=CREDIT, phase='complete' if len(rates) == 24 else 'incomplete',
                   data=dict(months=len(rates), events=len(flat), negative=sum(r < 0 for r in flat),
                             zero=sum(r == 0 for r in flat), positive=sum(r > 0 for r in flat),
                             net_negative_months=sum(sum(seq) < 0 for seq in rates.values()),
                             max_abs_offset_ms=max(delay.values(), default=None),
                             missing_months=MONTHS[len(rates):], spot_hash=SPOT_HASH, spot_rows=sum(map(len,spot.values())),
                             minimum_as_of=btc['asof'], spot_minimum=minimum,
                             minimum_source_hash=digest(LOCAL / 'Reference.json')),
                   counts=dict(observed_trade_fills=0, paired_execution_quotes=0, simulated_trade_exits=0,
                               real_trades=0, confirmed_payouts=0, modeled_funding_cases=len(TESTS)),
                   cases={}, hurdles={}, spot={}, shocks={})
    detail = dict(credit=CREDIT, calendar={}, cases={})
    first_open = spot[MONTHS[0]][0][0]
    for ym, seq in rates.items():
        bars = spot[ym]
        detail['calendar'][ym] = dict(events=len(seq), negative=sum(r < 0 for r in seq),
            simple_rate=sum(seq), credits_only=sum(r for r in seq if r > 0),
            max_abs_offset_ms=delay[ym], high_vs_open=max(b[1] for b in bars)/bars[0][0]-1,
            spot_close_vs_first_open=bars[-1][-1]/first_open-1, spot_days=len(bars))
    if rates:
        largest = max(detail['calendar'], key=lambda ym: detail['calendar'][ym]['high_vs_open'])
        summary['shocks']['largest_spot_month'] = largest
        summary['shocks']['largest_high_above_open'] = detail['calendar'][largest]['high_vs_open']
        for label, c in TESTS:
            detail['cases'][label], summary['cases'][label] = path(rates, label, c)
        for label, c in TESTS[1:]:
            summary['spot'][label] = {}
            for ym, info in detail['calendar'].items():
                all_btc = P/(1+c)*(1+info['spot_close_vs_first_open'])*(1-c)
                summary['spot'][label][ym] = dict(all_btc=all_btc, half_btc=(P+all_btc)/2, cash=P)
    for label, c in TESTS[1:]:
        required = (1+DUE/P)*(1+2*c)
        annual = (D('2.2')**(D(1)/12))*(1+2*c)
        summary['hurdles'][label] = dict(
            pilot_per_leg=D(8)/(2+4*c), pilot_cost_reserve=D(8)*4*c/(2+4*c),
            minimum_budget_for_spot=minimum*(2+4*c), full_bill_month_funding_multiplier=required,
            constant_rate_each_8h_30_days_for_bill=2*(required**(D(1)/90)-1),
            constant_rate_each_8h_30_days_for_88k=2*(annual**(D(1)/90)-1))
    summary['shocks']['isolated_cash_left_before_maintenance_and_fees'] = {
        f'+{x}%': P/2*(1-D(x)/100) for x in (25,50,100)}
    summary['shocks']['one_percent_adverse_basis_on_20k'] = -P/200
    dump('Summary.json', summary)
    dump('Monthly.json', detail)
    print(summary['phase'], len(flat), 'events')


if __name__ == '__main__':
    main()
