"""Derived descriptive comparisons from sealed account ledgers, without price data."""
import json, csv
from collections import defaultdict
from statistics import median
from market import ROOT, D, check, sha, NAMES
from study import MAIN, RATES, CAPITAL, OMIT, record, dump

def rows(name):
    with (ROOT/name).open(encoding='utf8') as f:
        yield from csv.DictReader(f)

def dollars(x):
    return float(round(D(x),2))

def key(r):
    return tuple(r[k] for k in ('span','policy','cost','mode'))

def total(rows,field):
    return sum(D(r[field]) for r in rows)

def report():
    run = json.loads((ROOT/'Run.json').read_text('utf8'))
    check(not run['withheld'] and run['missing_required_marks']==0,'withheld comparison')
    for f,info in run['files'].items():
        check(sha(ROOT/f)==info['sha256'],'changed inputs')
    accounts = {key(r):r for r in rows('Accounts.csv')}
    long = defaultdict(list)
    trades = defaultdict(list)
    for r in rows('Months.csv'):
        if r['span']=='Long':
            long[key(r)].append(r)
    for r in rows('Trades.csv'):
        trades[key(r)].append(r)
    fresh = sorted({k[0] for k in accounts if len(k[0])==7})
    check(len(fresh)==67,'rolling count')
    annual, periods = [],[]
    for cost in RATES:
        for p in MAIN:
            for mode in ('Keep','Draw'):
                series = long['Long',p,cost,mode]
                check(len(series)==78,'full path')
                for i,first in enumerate(fresh):
                    year = series[i:i+12]
                    entry = accounts[first,p,cost,mode]
                    opening = D(series[i-1]['economic']) if i else CAPITAL
                    check(first==year[0]['month'],'calendar')
                    annual.append(dict(policy=p,cost=cost,mode=mode,first=first,last=year[-1]['month'],
                          fresh_end=entry['economic'],fresh_gain=D(entry['economic'])-CAPITAL,
                          fresh_paid=entry['paid'],fresh_full=entry['full_payments'],
                          fresh_drawdown=entry['max_drawdown'],continuing_start=opening,
                          continuing_change=total(year,'change'),continuing_paid_for=total(year,'due'),
                          continuing_full=sum(D(r['due'])==4000 for r in year)))
                segments = [(0,12),(0,16),(12,16),(12,78),(0,48),(48,78),(0,78)]
                segments += [(i,min(i+12,78)) for i in range(12,78,12)]
                for i,j in segments:
                    block = series[i:j]
                    delta = total(block,'change')
                    opening = D(series[i-1]['economic']) if i else CAPITAL
                    check(abs(D(block[-1]['economic'])-opening-delta)<D('1e-30'),'segment')
                    periods.append(dict(policy=p,cost=cost,mode=mode,first=block[0]['month'],
                        last=block[-1]['month'],months=j-i,opening=opening,economic=block[-1]['economic'],
                        gain=delta,avg_month=delta/(j-i),liquid_after_releases=block[-1]['liquid'],
                        realized_to_date=block[-1]['realized'],open_pnl=block[-1]['open_pnl'],
                        months_4000=sum(D(r['change'])>=4000 for r in block),
                        losses=sum(D(r['change'])<0 for r in block),
                        worst=min(D(r['change']) for r in block),
                        paid_for=total(block,'due'),paid_through=block[-1]['paid'],
                        full_payments=sum(D(r['due'])==4000 for r in block),
                        closures=total(block,'closures')))
    dump('Years.csv',annual)
    dump('Periods.csv',periods)
    delayed = {(r['policy'],r['cost']):r for r in rows('wait_for_growth/Accounts.csv')}
    summary = dict(study='PIP-254',calendar=['2020-01','2026-06'],initial_usd=40000,
                   qualification=False,scope='Retrospective simulation only. No real funds or forecast.',
                   status='No persistent advantage over equal allocation. No reliable $4,000 monthly income.',
                   lead='adaptive_cross',review='independent/Review.md',attribution='challenge/Review.md',
                   counts=dict(paths=len(accounts),withheld=0,monthly_rows=run['files']['Months.csv']['rows'],
                               long_orders=run['files']['Trades.csv']['rows'],unsupported_buys=run['rejected_buys'],
                               missing_marks=run['missing_required_marks']))
    for c in RATES:
        label = ('Long','Adaptive',c,'Keep')
        a = accounts[label]
        keep = long[label]
        dist = long['Long','Adaptive',c,'Draw']
        draw = accounts['Long','Adaptive',c,'Draw']
        wait = delayed['Adaptive',c]
        fresh_paths = [r for r in annual if r['policy']=='Adaptive' and r['cost']==c and r['mode']=='Keep']
        best_year = max(fresh_paths,key=lambda r:r['continuing_change'])
        fresh_by_money = sorted(fresh_paths,key=lambda r:D(r['fresh_end']))
        best_m = max(keep,key=lambda r:D(r['change']))
        worst_m = min(keep,key=lambda r:D(r['change']))
        val = lambda p,s='Long':D(accounts[s,p,c,'Keep']['economic'])
        summary[c] = dict(retained={s:{p:dollars(val(p,s)) for p in MAIN} for s in ('Long','Early','Late')},
            adaptive=dict(net=dollars(val('Adaptive')-CAPITAL),mean_gain=dollars((val('Adaptive')-CAPITAL)/78),
                 vs_equal=dollars(val('Adaptive')-val('Equal')),vs_matched=dollars(val('Adaptive')-val('Matched')),
                 month12=dollars(keep[11]['economic']),month16=dollars(keep[15]['economic']),
                 month12_realized=dollars(keep[11]['realized']),month12_open=dollars(keep[11]['open_pnl']),
                 fees=dollars(a['fees']),turnover=dollars(total(trades[label],'gross')),buys=int(a['buys']),
                 sales=int(a['sales']),full_exits=int(a['closures']),
                 terminal_exits=sum(r['leg']=='End' for r in trades[label]),
                 drawdown_pct=round(100*float(a['max_drawdown']),4),peak=a['dd_peak'],trough=a['dd_trough'],
                 max_dollar_decline=dollars(a['dd_dollars']),peak_coin_pct=round(100*float(a['peak_coin_fraction']),4),
                 months_ge4000=int(a['gain_months']),losses=int(a['loss_months']),
                 worst=[worst_m['month'],dollars(worst_m['change'])],best=[best_m['month'],dollars(best_m['change'])],
                 gain_without_best_month=dollars(val('Adaptive')-CAPITAL-D(best_m['change'])),
                 realized_by_asset={s:dollars(a[s+'_pnl']) for s in NAMES},
                 remove_to_cash_end={s:dollars(val('Adaptive_no_'+s)) for s in OMIT}),
            years=dict(fresh_n=67,fresh_gained_48000=sum(r['fresh_gain']>=48000 for r in fresh_paths),
                 fresh_losses=sum(r['fresh_gain']<0 for r in fresh_paths),
                 fresh_wins={p:sum(val('Adaptive',s)>val(p,s) for s in fresh) for p in ('Equal','Matched','SPY','QQQ','AI','Mix')},
                 fresh_end_low_median_high=[[r['first'],dollars(r['fresh_end'])] for r in fresh_by_money[::33]],
                 continuing_gained_48000=sum(r['continuing_change']>=48000 for r in fresh_paths),
                 best_continuing=[best_year['first'],best_year['last'],dollars(best_year['continuing_change'])]),
            draw=dict(paid=dollars(draw['paid']),monthly_mean=dollars(D(draw['paid'])/78),
                 remaining=dollars(draw['cash']),remaining_plus_paid=dollars(draw['economic']),
                 months_below_initial=sum(D(r['liquid'])<CAPITAL for r in dist),
                 zero_months=sum(D(r['due'])==0 for r in dist),full_months=int(draw['full_payments']),
                 paid_for_first12=dollars(total(dist[:12],'due')),paid_through_first12=dollars(dist[11]['paid']),
                 terminal_after_settlement=dollars(dist[-1]['due']),
                 best_12_paid=dollars(max(total(dist[i:i+12],'due') for i in range(67)))),
            wait_until_80000=dict(trigger=wait['trigger'],level=dollars(wait['level']),
                 eligible=int(wait['eligible']),full_payments=int(wait['full_payments']),
                 longest_streak=int(wait['longest_streak']),first12=dollars(wait['first12']),
                 paid=dollars(wait['paid']),remaining=dollars(wait['cash']),
                 post_trigger_gain=dollars(wait['after_trigger']),change_in_capital=dollars(wait['change_in_capital'])))
    record('Summary.json',summary)

if __name__=='__main__':
    report()
