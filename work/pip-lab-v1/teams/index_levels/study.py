"""PIP-247. Private historical index diagnostics and one SPY experiment. No network."""
import csv
import hashlib
import io
import json
import math
import statistics
import sys
from datetime import datetime
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT.parents[1] / 'multi_asset'
LOCK = 'e52f047a3c802a6aebb79afed993a7862cc235d1691bd275bab3070f0c29d26a'
INDEX = {
    '^GSPC': ('S&P 500', 'SPY', 'S&P 500 fund'),
    '^IXIC': ('Nasdaq Composite', 'QQQ', 'Different index. QQQ follows the Nasdaq-100.'),
    '^DJI': ('Dow Jones Industrial Average', 'SPY', 'Dates only. No DIA in this archive.'),
    '^RUT': ('Russell 2000', 'IWM', 'Russell 2000 fund')
}
FUNDS = ('SPY', 'QQQ', 'IWM')
COSTS = {'standard': (1., .0005), 'stress': (1., .002), 'lower': (.35, .0001)}
START = 40000.
FIRST, LAST = '2014-12-31', '2026-07-17'
LO, HI = '2016-01-04', '2026-06-30'
ACCOUNT = 'strategy cost start end cash net turnover fees buys closures drawdown loss_months goal_months blocked exposed'.split()
MONTH = 'strategy cost month opening closing net turnover fees buys closures drawdown daily_min daily_max blocked exposed'.split()
TRADE = 'strategy cost entered sold opening cash net fees'.split()
DAILY = ['date', *INDEX, 'above']

def require(ok, what):
    if not ok:
        raise ValueError(what)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def put(name, data):
    path = ROOT / name
    require(path.resolve() == path and path.parent == ROOT, 'unsafe output')
    if not path.exists():
        with path.open('xb') as handle:
            handle.write(data)
    require(path.read_bytes() == data, 'changed result withheld ' + name)
    return digest(path)

def output(name, obj):
    return put(name, (json.dumps(obj, ensure_ascii=True, indent=2, allow_nan=False) + '\n').encode('ascii'))

def table(name, labels, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=labels, lineterminator='\n')
    writer.writeheader()
    for row in rows:
        require(row.keys() == set(labels), 'output fields')
        writer.writerow(row)
    return put(name, buf.getvalue().encode('ascii'))

def inputs():
    require(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__, 'Use Python 3.12 -B -I -S')
    lock = ROOT / 'Seal.json'
    require(digest(lock) == LOCK, 'changed seal')
    manifest = json.loads(lock.read_bytes())['sha256']
    for file, expected in manifest.items():
        path = (ROOT if file == 'Plan.md' else SRC) / file
        require(path.resolve() == path and digest(path) == expected, file + ' changed')
    meta = json.loads((SRC / 'Source.json').read_bytes())
    require(meta['source_sha256'] == manifest['Daily.parquet']
            and meta['daily_sha256'] == manifest['Adjusted.csv'], 'source receipt')
    with (SRC / 'Adjusted.csv').open('r', encoding='ascii', newline='') as f:
        data = list(csv.DictReader(f))
    dates = [row['Date'] for row in data]
    require(len(dates) == 2902 and sorted(set(dates)) == dates and
            dates[0] == FIRST and dates[-1] == LAST, 'reference calendar')
    sys.path.insert(0, str(SRC / 'vendor'))
    import duckdb
    require(duckdb.__version__ == '1.4.4', 'reader version')
    db = duckdb.connect(':memory:', config={'threads':'2','autoinstall_known_extensions':'false',
            'allow_unsigned_extensions':'false','autoload_known_extensions':'false'})
    try:
        raw = db.read_parquet(str(SRC / 'Daily.parquet'))
        cols = ['Date', *INDEX, *FUNDS]
        require(set(cols) <= set(raw.columns) and not set(('DIA','ONEQ','^NDX')) & set(raw.columns),
                'instrument coverage changed')
        view = raw.project(','.join('"' + s + '"' for s in cols))
        rows = view.filter(f"Date BETWEEN '{FIRST}' AND '{LAST}'").fetchall()
    finally:
        db.close()
    return panel(rows, data, dates, cols)

def panel(rows, data, dates, cols):
    values = {key: [] for key in cols[1:]}
    allowed = set(dates)
    observed, empty = [], []
    for row in rows:
        ts = row[0]
        require(type(ts) is datetime and ts == datetime.combine(ts.date(), datetime.min.time()), 'date type')
        day = ts.date().isoformat()
        if day not in allowed:
            require(all(x is None for x in row[1:]), day + ' unexpected observation')
            empty.append(day)
            continue
        require(len(observed) < len(dates) and day == dates[len(observed)], day + ' calendar gap or duplicate')
        record = data[len(observed)]
        for key, x in zip(cols[1:], row[1:], strict=True):
            require(type(x) is float and math.isfinite(x) and x > 0, day + ' invalid ' + key)
            if key in FUNDS:
                require(x == float(record[key]), day + ' fund mismatch ' + key)
            values[key].append(x)
        observed.append(day)
    require(observed == dates and empty == ['2026-05-25'], 'incomplete session history')
    return dates, values, empty

def scores(series):
    """Use exact sums of the received binary values. No later price enters a flag."""
    rolling = Fraction()
    flags = []
    for i, x in enumerate(series):
        current = Fraction(x)
        rolling += current
        if i >= 200:
            rolling -= Fraction(series[i - 200])
        flags.append(int(200 * current > rolling) if i >= 199 else None)
    return flags

def daily(dates, values):
    flags = {key: scores(values[key]) for key in INDEX}
    return [{'date': day, **{key: f[i] for key, f in flags.items()},
             'above': sum(f[i] for f in flags.values()) if i >= 199 else None}
            for i, day in enumerate(dates)]

def pct(x):
    return round(100 * x, 6)

def observe(dates, values, rows, empty, as_of):
    require(as_of in dates, 'No US session on this date in the sealed archive')
    i = dates.index(as_of)
    obs = []
    for symbol, (name, fund, relationship) in INDEX.items():
        s = values[symbol][:i + 1]
        fund_values = values[fund][:i + 1]
        pairs = [(b/a - 1, d/c - 1) for a,b,c,d in zip(s,s[1:],fund_values,fund_values[1:])]
        # Only matched index families are compared economically. Rates are descriptive.
        paired = fund in ('SPY','IWM') and symbol in ('^GSPC','^RUT')
        direction = sum((a > 0) == (b > 0) and (a < 0) == (b < 0) for a,b in pairs) if paired else None
        obs.append(dict(symbol=symbol, name=name, observations=i+1, first=dates[0], last=as_of,
            comparator=fund, relationship=relationship, paired_sessions=i+1, missing=0,
            paired_changes=len(pairs), same_direction=direction,
            day_pct=pct(s[-1]/s[-2]-1) if i else None,
            days21_pct=pct(s[-1]/s[-22]-1) if i >= 21 else None,
            vs_ma200_pct=pct(200*s[-1]/math.fsum(s[-200:])-1) if i >= 199 else None,
            above=bool(rows[i][symbol]) if i >= 199 else None))
    return dict(task='PIP-247', as_of=as_of, prior=dates[i-1] if i else None,
        sessions=i+1, valid_breadth_sessions=max(0, i+1-199), above=rows[i]['above'],
        indexes=obs, excluded_blank_dates=[d for d in empty if d <= as_of],
        missing=0, duplicate_sessions=0, invalid=0, inferred_prices=0,
        unavailable=['DIA','ONEQ','^NDX'], historical_only=True, current_market_status='unknown')

def run(dates, prices, signal, a, b, strategy, cost):
    require(strategy in ('spy', 'breadth') and 0 < a < b < len(dates), 'simulation bounds')
    fixed, rate = COSTS[cost]
    labels = dict(strategy=strategy, cost=cost)
    cash, units, last, peak, dd, release = START, 0., START, START, 0., a
    trades, months = [], []
    for j in range(a, b+1):
        price, day = prices[j], dates[j]
        require(math.isfinite(price) and price > 0 and signal[j-1] is not None, 'unpriced ' + day)
        if j == a or day[:7] != dates[j-1][:7]:
            month = dict(**labels, month=day[:7], opening=last, turnover=0., fees=0.,
                         buys=0, closures=0, daily_min=math.inf, daily_max=-math.inf,
                         blocked=0, exposed=0)
        desired = (strategy == 'spy' or signal[j-1] >= 3) and j < b
        if units and not desired:
            gross = units * price
            fee = fixed + rate * gross
            cash = gross - fee
            units = 0.
            release = j+3
            month['turnover'] += gross
            month['fees'] += fee
            month['closures'] += 1
            trades.append(dict(**labels, entered=entered, sold=day, opening=old_cash,
                               cash=cash, net=cash-old_cash, fees=entry_fee+fee))
        elif not units and desired:
            if j < release:
                month['blocked'] += 1
            elif cash >= 25.:
                old_cash, entered = cash, day
                spend = (cash-fixed)/(1+rate)
                entry_fee = fixed+rate*spend
                require(abs(cash-spend-entry_fee) < 1.e-6, 'entry reconciliation')
                units, cash = spend/price, 0.
                month['turnover'] += spend
                month['fees'] += entry_fee
                month['buys'] += 1
        month['exposed'] += int(units > 0)
        last = units * price * (1 - rate) - fixed if units else cash
        require(math.isfinite(last) and last >= 0., 'unfunded')
        peak = max(peak, last)
        dd = max(dd, 1 - last/peak)
        month['daily_min'] = min(month['daily_min'], last)
        month['daily_max'] = max(month['daily_max'], last)
        if j == b or dates[j+1][:7] != day[:7]:
            month.update(closing=last, net=last-month['opening'], drawdown=dd)
            months.append(month)
    totals = {k:sum(m[k] for m in months) for k in ('turnover','fees','buys','closures','blocked','exposed')}
    acc = dict(**labels, start=months[0]['month'], end=months[-1]['month'], cash=cash, net=cash-START,
               drawdown=dd, loss_months=sum(m['net']<0 for m in months),
               goal_months=sum(m['net']>=4000. for m in months), **totals)
    require(units == 0 and acc['closures'] == acc['buys'] == len(trades), 'unclosed position')
    require(abs(sum(t['fees'] for t in trades)-acc['fees']) < 1e-6, 'fees')
    for history in (trades, months):
        require(abs(math.fsum(row['net'] for row in history)-acc['net']) < 1e-6, 'net changes')
    return acc, months, trades

def stress_skip(dates, prices, cost, trades):
    if not trades:
        return None
    best = max(trades, key=lambda t:t['net'])
    if best['net'] <= 0:
        return None
    flat, rate = COSTS[cost]
    cash = START
    for t in trades:
        if t is best:
            continue
        require(cash >= 25, 'skip sensitivity size')
        q = (cash-flat)/(1+rate)/prices[dates.index(t['entered'])]
        cash = q*prices[dates.index(t['sold'])]*(1-rate)-flat
    return {k:best[k] for k in ('entered','sold')} | dict(net=round(best['net'],2), without_cash=round(cash,2))

def describe(acc, months, trades, starts, holds, dates, prices):
    money = lambda x: round(x,2)
    bottom = min(months, key=lambda x:x['net'])
    worst = min(starts, key=lambda x:x['cash'])
    best = max(starts, key=lambda x:x['cash'])
    jan = [s for s in starts if s['start'].endswith('-01')]
    require(len(jan) == 10 and months[59]['month'] == '2020-12', 'report calendar')
    return dict(cash=money(acc['cash']), net=money(acc['net']), drawdown_pct=pct(acc['drawdown']),
        closures=acc['closures'], winning_closures=sum(t['net']>0 for t in trades),
        fees=money(acc['fees']), turnover=money(acc['turnover']), exposed=acc['exposed'], blocked=acc['blocked'],
        loss_months=acc['loss_months'], goal_months=acc['goal_months'], monthly_average=money(acc['net']/126),
        worst_month=bottom['month'], worst_net=money(bottom['net']), first_12=money(months[11]['closing']),
        first_16=money(months[15]['closing']), early_net=money(months[59]['closing']-START),
        later_net=money(acc['cash']-months[59]['closing']),
        early_pct=pct(months[59]['closing']/START-1), later_pct=pct(acc['cash']/months[59]['closing']-1),
        annual_starts=len(starts), annual_target_hits=sum(s['net']>=48000 for s in starts),
        annual_loss_years=sum(s['net']<0 for s in starts),
        annual_win_vs_spy=sum(s['cash']>h['cash']+1e-7 for s,h in zip(starts,holds,strict=True)),
        annual_target_and_beat_spy=sum(s['net']>=48000 and s['cash']>h['cash']+1e-7 for s,h in zip(starts,holds,strict=True)),
        january_starts=len(jan), january_hits=sum(s['net']>=48000 for s in jan),
        january_win_vs_spy=sum(s['start'].endswith('-01') and s['cash']>h['cash']+1e-7 for s,h in zip(starts,holds,strict=True)),
        best_annual_start=best['start'], best_annual_cash=money(best['cash']),
        median_annual_cash=money(statistics.median(s['cash'] for s in starts)),
        worst_annual_start=worst['start'], worst_annual_cash=money(worst['cash']),
        strongest_skipped=stress_skip(dates, prices, acc['cost'], trades))

def match_prior(name, rows, keys):
    file = SRC / 'results' / name
    with file.open('r',encoding='ascii',newline='') as f:
        prior = {tuple(row[k] for k in keys): row for row in csv.DictReader(f)
                 if row['strategy']=='spy' and row['mode']=='retain'}
    count, error = 0, 0.
    for row in rows:
        if row['strategy'] != 'spy':
            continue
        ref = prior.pop(tuple(row[k] for k in keys))
        for k,v in row.items():
            if k in ref and isinstance(v,(int,float)):
                gap = abs(v-float(ref[k]))
                require(gap < 1e-5, 'PIP-241 control mismatch ' + name + ' ' + k)
                count += 1
                error = max(error, gap)
    require(not prior, 'unmatched controls')
    return dict(fields=count, max_abs_difference=error, source_sha256=digest(file))

def study():
    dates, values, empty = inputs()
    rows = daily(dates, values)
    if len(sys.argv) == 3 and sys.argv[1] == '--as-of':
        print(json.dumps(observe(dates,values,rows,empty,sys.argv[2]),indent=2))
        return
    require(len(sys.argv)==1, 'expected --as-of YYYY-MM-DD or no argument')
    summary = observe(dates, values, rows, empty, LAST)
    lo, hi = dates.index(LO), dates.index(HI)
    bounds = [j for j in range(lo,hi+1) if dates[j][:7] != dates[j-1][:7]] + [hi+1]
    require(len(bounds) == 127, 'monthly bounds')
    signal = [r['above'] for r in rows]
    prices = values['SPY']
    report = dict(start=LO,end=HI,months=126,sessions=hi-lo+1,capital=START,cash_control=START,
                  withdrawals=0,confirmed_fills=0,unpriced_simulated_exits=0,
                  counts_by_prior_above=[signal[lo-1:hi].count(n) for n in range(5)])
    accounts, months, trades, starts = [], [], [], []
    for cost in COSTS:
        batch, years = {}, {}
        for key in ('breadth','spy'):
            batch[key] = run(dates, prices, signal, lo, hi, key, cost)
            ac, mo, tr = batch[key]
            accounts.append(ac)
            months.extend(mo)
            trades.extend(tr)
            years[key] = [run(dates,prices,signal,bounds[i],bounds[i+12]-1,key,cost)[0] for i in range(115)]
            starts.extend(years[key])
        report[cost] = {key:describe(*batch[key],years[key],years['spy'],dates,prices) for key in batch}
    summary['test'] = report
    checks = {name:match_prior(name, data, keys) for name, data, keys in
        [('Accounts.csv',accounts,['cost','start']),('Starts.csv',starts,['cost','start']),
         ('Months.csv',months,['cost','month'])]}
    require(len(rows)==2902 and len(months)==756 and len(starts)==690 and len(accounts)==6, 'shape')
    files = {name:table(name, fields, data) for name,fields,data in
        [('Daily.csv',DAILY,rows),('Accounts.csv',ACCOUNT,accounts), ('Months.csv',MONTH,months),
         ('Trades.csv',TRADE,trades), ('Starts.csv',ACCOUNT,starts)]}
    files['Summary.json'] = output('Summary.json',summary)
    receipt = dict(protocol=LOCK, script=digest(Path(__file__)), reader='DuckDB 1.4.4',
                   python=sys.version.split()[0], outputs=files, pip241_spy_checks=checks)
    print('Receipt',output('Receipt.json',receipt))

if __name__ == '__main__':
    study()
