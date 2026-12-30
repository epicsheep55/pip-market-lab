"""PIP-266 independent offline audit. Do not export individual prices."""
from pathlib import Path
from datetime import date, timedelta
from dateutil.easter import easter
from dateutil.relativedelta import relativedelta, MO, TH
import csv, hashlib, json, math, sys
from collections import Counter
from statistics import median

HERE = Path(__file__).resolve().parent
UP = HERE.parent
ARCH = HERE.parents[2] / 'multi_asset'
sys.path.insert(0, str(ARCH / 'vendor'))
import pyarrow.parquet as parquet
import pyarrow

PARQUET = '89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b'
CSV = '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
FIRST = date(2014, 12, 31)
LAST = date(2026, 7, 17)
CAPITAL = 40000.0
FEES = {'lower': (.35, .0001), 'standard': (1., .0005), 'stress': (1., .002)}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check(ok, detail):
    if not ok:
        raise ValueError(detail)

def dates():
    leave = {date(2018, 12, 5), date(2025, 1, 9)}
    day = timedelta(days=1)
    for y in range(2015, 2027):
        ny = date(y, 1, 1)
        leave.add(ny + day * (ny.weekday() == 6))
        leave.update([date(y, 1, 1) + relativedelta(weekday=MO(3)),
                      date(y, 2, 1) + relativedelta(weekday=MO(3)),
                      date(y, 5, 31) + relativedelta(weekday=MO(-1)),
                      date(y, 9, 1) + relativedelta(weekday=MO(1)),
                      date(y, 11, 1) + relativedelta(weekday=TH(4)),
                      easter(y) - 2*day])
        for d in [date(y, 7, 4), date(y, 12, 25)] + ([date(y, 6, 19)] if y >= 2022 else []):
            leave.add(d + day * {5: -1, 6: 1}.get(d.weekday(), 0))
    return [d.isoformat() for i in range(1 + (LAST-FIRST).days) if (d := FIRST+day*i).weekday() < 5 and d not in leave]

def validate(archive, expected):
    check(list(archive) == expected, 'wrong session calendar')
    check(all(p is not None and math.isfinite(p) and p > 0 for row in archive.values() for p in row.values()), 'unusable mark')

def data(symbols):
    check(sys.version_info[:2] == (3, 12) and pyarrow.__version__ == '20.0.0', 'runtime')
    check(digest(ARCH/'Daily.parquet') == PARQUET and digest(ARCH/'Adjusted.csv') == CSV, 'archive changed')
    expected = dates()
    check(len(expected) == 2902, 'session count')
    by_day, off = {}, []
    wanted = set(expected)
    for row in parquet.ParquetFile(ARCH/'Daily.parquet').read(columns=['Date']+sorted(symbols), use_threads=False).to_pylist():
        day = row.pop('Date').date()
        if FIRST <= day <= LAST:
            stamp = day.isoformat()
            if stamp in wanted:
                check(stamp not in by_day, 'duplicate')
                by_day[stamp] = row
            else:
                check(all(v is None or math.isnan(v) for v in row.values()), 'unexpected session')
                off.append(stamp)
    validate(by_day, expected)
    with (ARCH/'Adjusted.csv').open('r', encoding='ascii', newline='') as stream:
        ref = csv.DictReader(stream)
        common = sorted(set(ref.fieldnames) & set(symbols))
        for row, day in zip(ref, expected, strict=True):
            check(row['Date'] == day and all(by_day[day][s] == float(row[s]) for s in common), 'CSV parity')
    checks = dict(sessions=len(expected), symbols=sorted(symbols), matching_csv_fields=common,
                  unpriced=0, excluded=off, pyarrow=pyarrow.__version__, python=sys.version.split()[0],
                  parquet=PARQUET, csv=CSV, scored_days=sum('2016-01' <= d < '2026-07' for d in expected),
                  partial_days=sum('2026-07' <= d for d in expected))
    return by_day, checks

def fault_check(days):
    expected = list(days)
    broken = days.copy()
    del broken[expected[-14]]
    blanks = days.copy()
    blanks[expected[-14]] = {**days[expected[-14]], 'VNQ': float('nan')}
    for test in [broken, blanks]:
        try:
            validate(test, expected)
        except ValueError:
            continue
        raise AssertionError('bad input accepted')
    return ['missing session rejected', 'missing VNQ rejected']


PLAN = '3c0e6010b8fa62cb9d94bf430c5811b123d2896789045158dd91d93f80f6995d'
GROWTH = dict(EFA=20, EEM=10, VNQ=15, IWM=10, XLK=10)
FULL = {**GROWTH, 'GLD': 10, 'IEF': 15, 'TIP': 10}

def rule(past):
    check(len(past) == 127, 'signal window')
    units = {s: w / past[0][s] for s, w in GROWTH.items()}
    scores = [math.fsum(q * row[s] for s, q in units.items()) for row in past]
    adaptive = {s: w/100 for s, w in FULL.items()}
    state = 'normal'
    if scores[-1] <= 0.9 * max(scores):
        for s in GROWTH:
            adaptive[s] /= 2
        state = 'cash'
        if past[-1]['IEF'] > past[-64]['IEF']:
            state = 'bonds'
            adaptive['IEF'] += .325
    return adaptive, state

def scenarios(archive):
    days = list(archive)
    quotes = list(archive.values())
    months = {}
    for i, d in enumerate(days):
        if '2016-01' <= d < '2026-07':
            months.setdefault(d[:7], []).append(i)
    mdates = list(months)
    first, last = months[mdates[0]][0], months[mdates[-1]][-1]
    rank = sorted(FULL, key=lambda s: (-quotes[last][s] / quotes[first][s], s))
    check(len(months) == 126 and min(map(len, months.values())) > 4, 'short history')
    fixed = {s: w / 100 for s, w in FULL.items()}
    half = {s: v / (2 if s in GROWTH else 1) for s, v in fixed.items()}
    stocks = {s: w/65 for s, w in GROWTH.items()}
    bonds = {'IEF': .6, 'TIP': .4}
    balanced = {**{s: .6*w for s, w in stocks.items()}, 'IEF': .24, 'TIP': .16}
    jobs, signals = {}, {}
    market = []
    for month, indexes in months.items():
        i = indexes[0]
        check(days[i-1][:7] < month, 'same month signal')
        w, state = rule(quotes[i-127:i])
        signals[month] = {'through': days[i-1], 'state': state, 'weights': w}
        targets = dict(adaptive=w, fixed=fixed, hold=fixed, half=half, stocks=stocks,
                       bonds=bonds, balanced=balanced, cash={}, spy={'SPY': 1.}, qqq={'QQQ': 1.})
        for family in ('adaptive', 'fixed'):
            for removed in FULL:
                targets[family+'_no_'+removed] = {s: weight for s, weight in targets[family].items() if s != removed}
        for key, weights in targets.items():
            check(all(0 < x <= 1 for x in weights.values()) and sum(weights.values()) <= 1.00000001,
                  'infeasible target')
            jobs.setdefault(key, []).append(weights)
        # A daily gross return panel drives dollar holdings, with no share ledger.
        market.append((month, [(days[j], {s: p / quotes[j-1][s] for s, p in quotes[j].items()})
                               for j in indexes]))
    return jobs, signals, market, rank

def replay(market, weights, key, schedule, policy, a, b, capture=False, seed=CAPITAL):
    f, r = FEES[schedule]
    capital = seed
    cash = seed
    nominal = {}
    wealth = seed
    maximum, trough = seed, 0.
    peak_date, trough_start, trough_end = 'opening', 'opening', 'opening'
    cumulative = 0.
    deferred = False
    journal, phases = [], []
    for i in range(a, b):
        month, days = market[i]
        current = weights[i]
        keep = key == 'hold' and i != a and policy == 'retain'
        buy_day = 3 if deferred else 0
        deferred = False
        turnover = fees = paid = 0.
        buys = sales = closures = 0
        low, high = math.inf, 0.
        opening = wealth
        for position, (date_id, returns) in enumerate(days):
            for s in nominal:
                nominal[s] *= returns[s]
            if position == 0 and nominal and not keep:
                pre = cash + math.fsum(nominal.values())
                for s, existing in list(nominal.items()):
                    desired = current.get(s, 0.) * pre
                    trim = existing - desired
                    if desired and trim < 25:
                        continue
                    if desired:
                        nominal[s] = desired
                    else:
                        closures += 1
                        del nominal[s]
                    fee = f + r*trim
                    turnover += trim
                    fees += fee
                    cash += trim - fee
                    sales += 1
                    buy_day = 3
                    if capture: phases.append((date_id, 'sell', s))
            if position == buy_day and not keep:
                pre = cash + math.fsum(nominal.values())
                buy = {s: w * pre - nominal.get(s, 0.) for s, w in current.items()}
                buy = {s: amount for s, amount in buy.items() if amount >= 25}
                pool = (cash - len(buy) * f) / (1 + r)
                if pool > 0 and buy:
                    allocated = min(math.fsum(buy.values()), pool)
                    total_charge = f*len(buy) + allocated*r
                    cash -= allocated + total_charge
                    turnover += allocated
                    fees += total_charge
                    buys += len(buy)
                    scale = allocated / math.fsum(buy.values())
                    for s, amount in buy.items():
                        nominal[s] = nominal.get(s, 0.) + amount*scale
                        if capture: phases.append((date_id, 'buy', s))
            gross = math.fsum(nominal.values())
            reserve = len(nominal) * f + gross * r
            wealth = cash + gross - reserve
            if position + 1 == len(days) and (policy == 'pay' or i+1 == b):
                cash = wealth
                turnover += gross
                sales += len(nominal)
                closures += len(nominal)
                fees += reserve
                deferred = bool(nominal)
                nominal.clear()
                if policy == 'pay':
                    paid = min(4000, max(0, math.floor((cash-capital) * 100 + 1.e-7) / 100))
                    cash -= paid
                    cumulative += paid
                    wealth = cash
                    check(paid == 0 or cash >= capital-1.e-7, 'payout below principal')
            check(cash >= -1.e-7 and wealth >= 0, 'cash deficit')
            equity = wealth + cumulative
            if equity > maximum:
                maximum, peak_date = equity, date_id
            if 1 - equity/maximum > trough:
                trough, trough_start, trough_end = 1 - equity/maximum, peak_date, date_id
            low, high = min(low, equity), max(high, equity)
        journal.append(dict(month=month, opening=opening, closing=wealth, net=wealth + paid - opening,
                            paid=paid, turnover=turnover, fees=fees, buys=buys, sales=sales,
                            closures=closures, drawdown=trough, daily_min=low, daily_max=high))
    net = cash + cumulative - capital
    check(not nominal and abs(net - math.fsum(k['net'] for k in journal)) < .000001, 'capital mismatch')
    out = dict(start=journal[0]['month'], end=journal[-1]['month'], months=len(journal),
               cash=cash, net=net, paid=cumulative, drawdown=trough, peak=trough_start, trough=trough_end,
               goal_months=sum(x['net'] >= 4000 for x in journal), full_payouts=sum(x['paid'] == 4000 for x in journal),
               loss_months=sum(x['net'] < 0 for x in journal))
    out.update({key: sum(x[key] for x in journal) for key in ('fees', 'turnover', 'buys', 'sales', 'closures')})
    return out, journal, phases

def adversarial(archive, signals, market, jobs):
    checks = fault_check(archive)
    def artificial(x, final_ief):
        sample = [dict.fromkeys(FULL, 1.) for _ in range(127)]
        sample[-1] = {**sample[-1], **{k:x for k in GROWTH}, 'IEF': final_ief}
        return rule(sample)
    check(artificial(.9, 1)[1] == 'cash' and artificial(.9, 1.01)[1] == 'bonds'
          and artificial(.900001, 1)[1] == 'normal', 'trigger edges')
    checks += ['exact 10% drawdown cuts risk', 'flat IEF assigns cash', '9.9999% drawdown keeps equity weights']
    altered = {d: (row if d < '2020-04' else {s: 1. for s in row}) for d, row in archive.items()}
    changed = scenarios(altered)[1]
    check(all(changed[m]==sig for m,sig in signals.items() if m <= '2020-04'), 'future dependency')
    checks += ['perturbing all prices from April 2020 leaves targets through April unchanged']
    small = replay(market, jobs['adaptive'], 'adaptive', 'standard', 'retain', 0, 126, seed=8)[0]
    check(small['buys'] == 0 and small['cash'] == 8, 'small account floor')
    checks += ['no qualifying orders on $8 at $25 minimum']
    for mode in ('retain','pay'):
        account, _, fills = replay(market, jobs['adaptive'], 'adaptive', 'standard',mode,0,126,True)
        monthly_sales = {x[:7] for x,side,_ in fills if side == 'sell'}
        days = {m: rows for m,rows in market}
        for stamp,side,_ in fills:
            if side == 'buy':
                ix = 3 if stamp[:7] in monthly_sales or (mode == 'pay' and stamp[:7] > '2016-01') else 0
                check(stamp == days[stamp[:7]][ix][0], 'unsettled reinvestment')
        checks.append(str(account['buys']) + ' '+mode+' purchases on correct sessions')
    return checks

def produce():
    import gzip, io
    check(digest(UP/'Plan.md') == PLAN, 'plan changed')
    archive, data_checks = data(set(FULL)|{'QQQ','SPY'})
    jobs, signals, market, ranking = scenarios(archive)
    checks = adversarial(archive, signals, market, jobs)
    tables = {s: [] for s in ('Targets','Accounts','Months','Starts','Segments')}
    summary = {'plan': PLAN, 'program': digest(Path(__file__)), 'data': data_checks, 'tests': checks,
               'order': ranking, 'signals': {m:d['state'] for m,d in signals.items() if d['state'] != 'normal'},
               'primary': {}, 'fresh': {}, 'stress': {}}
    for key, w in jobs.items():
        for month, weights in zip(signals, w, strict=True):
            tables['Targets'].extend(dict(strategy=key,month=month,symbol=s,weight=n) for s,n in weights.items())
        for schedule in FEES:
            for policy in ('retain','pay'):
                labels = dict(strategy=key, cost=schedule, mode=policy)
                def calc(a,b,table):
                    record,journal,_ = replay(market,w,key,schedule,policy,a,b)
                    tables[table].append({**labels,**record})
                    if table == 'Accounts':
                        tables['Months'].extend({**labels,**m} for m in journal)
                    return record
                account = calc(0,126,'Accounts')
                early = calc(0,60,'Segments')
                late = calc(60,126,'Segments')
                starts = [calc(j,j+12,'Starts') for j in range(115)]
                if key in ('adaptive','fixed','adaptive_no_'+ranking[0],'fixed_no_'+ranking[0]) and schedule == 'standard':
                    summary['primary'][key+'_'+policy] = account
                    summary['fresh'][key+'_'+policy] = dict(high_cash=max(k['cash'] for k in starts),
                            median_cash=median(k['cash'] for k in starts), low_cash=min(k['cash'] for k in starts),
                            full_year_goal=sum(k['net']>=48000 for k in starts), best_payout_count=max(k['full_payouts'] for k in starts))
                if key in ('adaptive','fixed') and policy == 'retain' and schedule in ('standard','stress'):
                    summary['stress'][key+'_'+schedule] = [[k['cash'],k['drawdown']] for k in (account,early,late)]
    summary['rows'] = {s: len(v) for s,v in tables.items()}
    # Keep the full independent comparison keyed locally, compressed, with no individual marks.
    path = HERE/'Model.json.gz'
    payload = json.dumps(tables,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
    path.write_bytes(gzip.compress(payload, compresslevel=3, mtime=0))
    summary['model'] = digest(path)
    (HERE/'Independent.json').write_text(json.dumps(summary,allow_nan=False,indent=2)+'\n',encoding='utf-8')
    print(summary['rows'], summary['stress'])

if __name__ == '__main__':
    produce()
