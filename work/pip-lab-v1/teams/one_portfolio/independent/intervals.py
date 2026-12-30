"""Verify every published fresh and continuing-window field from the independent ledger."""
from pathlib import Path
import sys,json
from statistics import median
from decimal import Decimal as D
from collections import defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cash_check import (HERE, KEY, SEED, PAY, PINS, checked, rows, unique, grouped,
                        same, require, digest, record)
AGREEMENT = '53820afc9a1714faf6932407080461f20599a7696730b4f0a9ce39e50b3db0f8'
VERIFIED = '00537a198030f4601f2d0dea2bba2312c314c789d8ed96fb2f93fe2f08441d55'

def compare(row, expected):
    require(row.keys()==expected.keys(), 'Field list')
    for k,v in expected.items():
        if str(v) != row[k]:
            same(v,row[k],k)
    return len(row)

def run(save):
    target = HERE.parent/'rolling'
    receipt = json.loads(checked(target/'Agreement.json',AGREEMENT))
    review = json.loads(checked(HERE/'Verified.json',VERIFIED))
    checked(HERE/'cash_check.py', review['code'])
    verified = unique(rows(HERE/'Verified.csv',review['details']))
    original = json.loads(checked(HERE/'Receipt.json', PINS['Receipt.json']))
    fresh = json.loads(checked(HERE/'rolling/Receipt.json', PINS['rolling/Receipt.json']))
    main = grouped(rows(HERE/'Months.csv',original['results']['Months.csv']))
    streams = grouped(rows(HERE/'rolling/Months.csv',fresh['outputs']['Months.csv']))
    annual = unique(rows(target/'Comparison.csv',receipt['files']['Comparison.csv']),('start',)+KEY[1:])
    totals = unique(rows(target/'Totals.csv',receipt['files']['Totals.csv']),KEY[1:])
    counts = defaultdict(list)
    n = t = 0
    for k,months in streams.items():
        start,policy,cost,mode = k
        r = verified[k]
        span = main[('Long',)+k[1:]]
        first = next(i for i,x in enumerate(span) if x['month']==start)
        subset = span[first:first+12]
        require([x['month'] for x in subset]==[x['month'] for x in months], 'Date match')
        prior = span[first-1] if first else dict(liquid=SEED,paid=0,realized=0)
        last = subset[-1]
        carried = sum(D(x['change']) for x in subset)
        fresh_gain = D(r['net'])
        undated = D(last['due']) if last is span[-1] else D(0)
        dated = D(last['paid']) - D(prior['paid']) - undated
        row = dict(start=start,policy=policy,cost=cost,mode=mode,last=last['month'],fresh_net=fresh_gain,
                   initial=SEED,meets=int(fresh_gain>=PAY*12),paid=D(r['paid']),cash=D(r['cash']),
                   full_months=int(r['full']),fees=r['fees'],continuing_start=D(prior['liquid'])+D(prior['paid']),
                   continuing_net=carried,continuing_meets=int(carried>=PAY*12),continuing_liquid_start=prior['liquid'],
                   continuing_paid_before=prior['paid'],continuing_liquid_end=last['liquid'],
                   continuing_recognized=D(last['realized'])-D(prior['realized']),
                   continuing_earned=sum(D(x['due']) for x in subset),continuing_dated_release=dated,
                   continuing_settled_unknown=undated,fresh_dated_release=r['dated_paid'],
                   fresh_settled_unknown=r['terminal_undated'],fresh_growth_months=sum(D(x['change'])>=PAY for x in months),
                   fresh_losses=sum(D(x['change'])<0 for x in months),fresh_below_principal=r['below_initial'],
                   closures=r['closures'],refused=sum(int(x['refused']) for x in months),
                   drawdown=D(r['economic_drawdown']),drawdown_peak_month=r['peak_month'],
                   drawdown_trough_month=r['trough_month'],max_dollar_decline=r['max_dollar_decline'])
        n += compare(annual.pop(k),row)
        counts[k[1:]].append(row)
    for key, records in counts.items():
        require(len(records)==67, 'Start count')
        policy,cost,mode = key
        top = max(records,key=lambda r:r['fresh_net'])
        bottom = min(records,key=lambda r:r['fresh_net'])
        paid = max(records,key=lambda r:r['paid'])
        summary = dict(policy=policy,cost=cost,mode=mode,windows=len(records),fresh_hits=sum(x['meets'] for x in records),
                continuing_hits=sum(x['continuing_meets'] for x in records),fresh_losses=sum(x['fresh_net']<0 for x in records),
                fresh_worst_start=bottom['start'],fresh_worst=bottom['fresh_net'],
                fresh_median=median(x['fresh_net'] for x in records),fresh_best_start=top['start'],fresh_best=top['fresh_net'],
                max_full_payments=max(x['full_months'] for x in records),
                all_twelve_paid=sum(x['full_months']==12 for x in records),max_paid=paid['paid'],
                max_paid_start=paid['start'] if mode=='Draw' else '',remaining_at_max_paid=paid['cash'] if mode=='Draw' else '',
                min_remaining=min(x['cash'] for x in records),below_principal=sum(x['cash']<SEED for x in records),
                worst_drawdown=max(x['drawdown'] for x in records),jointly_hit=sum(x['meets']*x['continuing_meets'] for x in records),
                starting_january_hits=sum(x['meets'] for x in records if x['start'].endswith('-01')))
        t += compare(totals.pop(key),summary)
    require(not annual and not totals and len(streams)==804 and len(counts)==12,'All rows')
    result = dict(comparison_rows=len(streams),comparison_fields=n,summary_rows=len(counts),summary_fields=t,
                  agreement=AGREEMENT,verified=VERIFIED,code=digest(Path(__file__).read_bytes()))
    print(record('Intervals.json',(json.dumps(result,sort_keys=True,indent=2)+'\n').encode('ascii'),save),n,t)

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,
            'Python 3.12 -I -B -S')
    require(sys.argv[1:] in (['save'],['check']), 'Mode')
    run(sys.argv[1]=='save')
