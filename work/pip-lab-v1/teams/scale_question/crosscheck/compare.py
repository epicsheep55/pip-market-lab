"""Compare sealed PIP-197 evidence after both independent runs, without importing either scorer."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, UTC
from decimal import Decimal, localcontext
import hashlib
import json
import math
from pathlib import Path
import struct
import sys


HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
LAB = LEAD.parent.parent
CASES = ('window','case','rate')
RATES = {'free':(0,0),'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}
TALLY = Counter()
TOTAL = Counter()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(folder,title):
    return json.loads((folder/(title+'.json')).read_bytes())


def identity(row,fields=CASES):
    return tuple(row[f] for f in fields)


def month(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')


def compare(group,actual,expected):
    if type(actual) is not type(expected) or actual != expected:
        raise AssertionError((group,actual,expected))
    TALLY[group] += 1


def match_rows(group,other,own):
    if len(other)!=len(own):
        raise AssertionError(group+' lengths')
    for a,b in zip(other,own,strict=True):
        if set(a)!=set(b):
            raise AssertionError(group+' fields')
        for f in a:
            compare(group,a[f],b[f])
        TOTAL[group]+=1


def compare_core():
    for title in ('Original','Accounts','Monthly','Slippage'):
        match_rows(title,read(LEAD,title),read(HERE,title))
    expected = [dict(window=r['window'],rate=r['rate'],small_net=r['small_net'],
                     scaled_net=r['scaled_net'],idle_net=r['idle_net'],
                     naive_net_times_5000=r['small_net']*r['factor'],fixed_difference=r['fixed_saved'],
                     flooring_difference=r['floor_residual']) for r in read(HERE,'Bridge')]
    match_rows('Scaling',read(LEAD,'Scaling'),expected)


def sales():
    ref = {(t['window'],t['decision']):t['ratio_hex'] for t in read(HERE,'Original')}
    funded, running, monthsets, events = {}, {}, defaultdict(list), defaultdict(list)
    table = []
    for trade in read(HERE,'Sales'):
        k = identity(trade)
        account = ACCOUNTS[k]
        before = running.get(k,account['start'])
        end = before+trade['net']
        q,f = RATES[trade['rate']]
        stake = trade['principal']
        ready = funded.get(k,True) and stake+2*f<=min(account['ceiling'],before//10)
        ratio = ref[trade['window'],trade['decision']]
        raw = {j:trade[j] for j in ('window','case','rate','decision','entry','symbol','sale','reason',
                                    'principal','debit','credit','net')}
        raw.update(q=q,f=f,ratio_hex=ratio,cash_before=before,arithmetic_end=end,budget_end=end if ready else '',
                   gross=math.floor(stake*float.fromhex(ratio))-stake)
        table.append({field:str(v) for field,v in raw.items()})
        running[k],funded[k] = end,ready
        monthsets[k,month(trade['sale'])].append(trade)
        events[k].append(trade)
    with (LEAD/'Sales.csv').open(encoding='ascii',newline='') as stream:
        match_rows('Sales',list(csv.DictReader(stream)),table)
    return monthsets,events


def opening_price(timestamp):
    meta = read(LAB/'inputs','majors')
    block = meta['symbols'].index('SOLUSDT')*meta['hours']
    t = (timestamp-meta['start'])//3600
    return struct.unpack_from('<d',(LAB/'inputs/majors.bin').read_bytes(),56*(block+t))[0]


def controls():
    previous = read(LAB/'run01','arm-11')['books']['majors']['outcomes']
    ratios={}
    for window, control in read(LEAD,'Controls').items():
        base, = (r for r in previous if r['phase']==window and r['scenario']=='standard')
        start = int(datetime.fromisoformat(base['start']+'-01T00:00:00+00:00').timestamp())+3600
        end = int(datetime.fromisoformat(base['end']+'-01T00:00:00+00:00').timestamp())-3600
        cash = opening_price(start)
        sale = opening_price(end)
        ratios[window] = sale/cash
        monthly = sorted({m['month'] for m in read(HERE,'Monthly') if m['window']==window})
        predicted = dict(entry=start,sale=end,entry_hex=cash.hex(),exit_hex=sale.hex(),
                         ratio_hex=(sale/cash).hex(),missing=0,months=monthly,
                         reviews=base['audit']['reviews'],stops=base['audit'].get('stop',0),
                         triggers=base['audit']['signals'])
        match_rows('Controls',[control],[predicted])
    return ratios


def monthly_checks(monthsets,events):
    months = read(HERE,'Monthly')
    by_case = defaultdict(list)
    for m,reported in zip(months,read(LEAD,'MonthChecks'),strict=True):
        key = identity(m)
        name = m['month']
        sold = monthsets[key,name]
        initial = ACCOUNTS[key]['start']
        bought = sum(month(t['entry'])==name for t in events[key])
        open_assets = [t['symbol'] for t in events[key] if month(t['entry'])<=name<month(t['sale'])]
        verify = dict(window=key[0],case=key[1],rate=key[2],month=name,
                      above_fixed=100*m['net']>initial,above_one=100*m['net']>m['opening'],
                      equals_fixed=100*m['net']==initial,equals_one=100*m['net']==m['opening'],
                      at_least_ten_thousand=m['net']>=10_000_000_000,purchases=bought,
                      cross_in=sum(month(t['entry'])!=name for t in sold),
                      open_symbol=open_assets[0] if open_assets else None,
                      stops=sum(t['reason']=='stop' for t in sold),wins=sum(t['net']>0 for t in sold))
        for field,value in verify.items():
            compare('MonthChecks',reported[field],value)
        ratio = Decimal(100*m['net'])/Decimal(m['opening'])
        compare('MonthChecks', abs(Decimal(reported['percent'])-ratio)<=Decimal('5.1e-13'),True)
        TOTAL['MonthChecks'] += 1
        by_case[key].append(m)
    return by_case


def check_cut(actual, prediction, group):
    for field in ('n','net','budget_end'):
        compare(group,actual[field],prediction[field])
    failure = actual['first_failure']
    compare(group,None if failure is None else failure['decision'],prediction['first_block'])
    compare(group,None if failure is None else failure['cash'],prediction['before_block'])
    compare(group,actual['above_cash'],prediction['net']>0)
    compare(group,actual['count_100'],prediction['n']>=100)
    if 'removed' in prediction:
        compare(group,actual['gain'],prediction['removed'])
    if 'above_sol' in prediction:
        compare(group,actual['above_sol'],prediction['above_sol'])


def detail_checks(grouped):
    data = read(HERE,'Details')
    by_case={}
    for mine,other in zip(data,read(LEAD,'Details'),strict=True):
        key = identity(mine)
        base = ACCOUNTS[key]
        compare('Details',identity(other),key)
        for field,name in (('fixed_cost','fixed_total'),('proportional_cost','proportional_total'),
                           ('equals_fixed','equal_fixed'),('equals_one','equal_one'),
                           ('flat_months','flat_months'),('arithmetic_end','arithmetic_end'),
                           ('all_reach_one','every_one'),('original_caps_compatible','original_caps_allow_size')):
            compare('Details',other[field],mine[name])
        compare('Details',other['sol_end'],base['start']+base['sol'])
        compare('Details',other['original_cap_budget_end'],base['budget_end'] if key[1]!='scaled' else None)
        compare('Details',other['highest_month_value'],max(r['net'] for r in grouped[key]))
        compare('Details',other['lowest_month_value'],min(r['net'] for r in grouped[key]))
        compare('Details',other['all_reach_fixed'],all(100*r['net']>=base['start'] for r in grouped[key]))
        reported = other['settled_gain_percent']
        compare('Details',reported['reaches_compound_target'],mine['meets_six_month_target'])
        compare('Details',abs(float(reported['constant_monthly_pct'])-100*mine['monthly_equivalent'])<1e-12,True)
        compare('Details',abs(float(reported['six_month_pct'])-100*mine['actual_fraction'])<1e-12,True)
        for mode,cut in mine['removed'].items():
            label = 'literal' if mode=='literal_month' else mode
            ref = other['cuts'][label]
            check_cut(ref,cut,'Details')
            omitted = cut['first_removed']
            if mode in ('literal_month','month') and omitted is not None:
                omitted = mine['highest_month']
            compare('Details',ref['removed'],omitted)
        TOTAL['Details']+=1
        by_case[key]=mine
    return by_case


def slippage_checks(details,ratios):
    for own, ext, limit in zip(read(HERE,'Tolerance'),read(LEAD,'Tolerance'),
                               read(HERE,'Slippage'),strict=True):
        key,mode = identity(own),own['mode']
        compare('Tolerance',identity(ext),key)
        compare('Tolerance',ext['mode'],mode)
        baseline = details[key]['removed'][mode]
        for field,point,price in (('initial',baseline,'original_q'),('pass',own['passing'],'cap_q'),
                                  ('fail',own['failing'],'fail_q')):
            actual = ext[field]
            if point is None:
                compare('Tolerance',actual,None)
                continue
            check_cut(actual,point,'Tolerance')
            compare('Tolerance',actual['total_q'],limit[price])
            stake = ACCOUNTS[key]['principal']
            ctrl = math.floor(stake*((1_000_000-limit[price])/1_000_000)**2*ratios[key[0]])
            compare('Tolerance',actual['sol'],ctrl-stake-2*RATES[key[2]][1])
        TOTAL['Tolerance']+=1
    shared = {(r['case'],r['rate']):r for r in read(LEAD,'Both')}
    for item in read(HERE,'Common'):
        pair = item['case'],item['rate']
        ext = shared[pair]['tests'][item['mode']]
        compare('Common',ext['common_extra_q'],item['extra_q'])
        compare('Common',ext['budgets_at_limit'],item['limits_funded'])
        for w,values in item['outcomes'].items():
            if values['common_cap'] is None:
                compare('Common',ext['at_common_limit'],{})
            else:
                check_cut(ext['at_common_limit'][w],values['common_cap'],'Common')
        TOTAL['Common']+=1


if __name__=='__main__':
    if sys.version_info[:2]!=(3,12) or not (sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError('Python 3.12 -B -I -S required')
    for path in (HERE,LEAD):
        for name,expected in read(path,'Receipt')['sha256'].items():
            compare('file hashes',sha(path/name),expected)
    ACCOUNTS = {identity(r):r for r in read(HERE,'Accounts')}
    compare_core()
    grouped = monthly_checks(*sales())
    slippage_checks(detail_checks(grouped),controls())
    report = dict(sha256={'compare.py':sha(Path(__file__)),'Receipt.json':sha(HERE/'Receipt.json'),
                          '../Receipt.json':sha(LEAD/'Receipt.json')},
                  checks=TALLY,rows=TOTAL,differences=0)
    data = (json.dumps(report,indent=2,sort_keys=True)+'\n').encode('ascii')
    target = HERE/'Agreement.json'
    if not target.exists():
        with target.open('xb') as stream:
            stream.write(data)
    if target.read_bytes()!=data:
        raise RuntimeError('Agreement changed')
    print(report)
