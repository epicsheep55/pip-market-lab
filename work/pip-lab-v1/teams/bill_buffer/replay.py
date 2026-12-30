"""Offline comparison in split-consistent entry units."""
from collections import defaultdict
from decimal import Decimal as D, getcontext
from itertools import product
import csv
import io
import json

from seal import ROOT, STUDY, verify, checked, require, save_new, json_bytes

getcontext().prec = 52
ZERO, ONE, BILL, START, FLOOR = map(D, (0, 1, 4000, 40000, 25))
EPS = D('1e-24')
YEARS = range(2016, 2026)
CHARGES = {'standard':D('.0005'), 'high':D('.002')}
POLICIES = {'two_lag':(2,1), 'one_lag':(1,1), 'one_close':(1,0)}

def read(name):
    with (STUDY / name).open(encoding='utf8', newline='') as f:
        return list(csv.DictReader(f))

def read_json(name):
    return json.loads((STUDY / name).read_text(encoding='utf8'))

def amount(x, places=2):
    return f'{ZERO if abs(x)<EPS else x:.{places}f}'

def output(rows):
    data = io.StringIO(newline='')
    writer = csv.DictWriter(data, fieldnames=rows[0].keys(), lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k:amount(v,14) if isinstance(v,D) else v for k,v in row.items()})
    return data.getvalue().encode()

def check_inputs(calendar, register, factors, yields, actions, coverage, sources):
    require(sorted(set(calendar)) == calendar, 'duplicate or unordered sessions')
    ends = {day[:7]:day for day in calendar}
    dates = {y:[ends[f'{y-1}-12']] + [ends[f'{y}-{m:02}'] for m in range(1,13)] for y in YEARS}
    names = {y:[] for y in YEARS}
    for row in sorted(register, key=lambda r:(r['year'],int(r['rank']))):
        y, k = int(row['year']), row['ticker']
        require(row['published'] < row['start'] == dates[y][0] and row['end'] == dates[y][-1], 'ineligible publication or dates')
        require(int(row['rank']) == len(names[y])+1 and k not in names[y], 'duplicate issuer or rank')
        names[y].append(k)
    require(all(len(ks)==3 for ks in names.values()), 'missing rank')
    require([y for y in YEARS if 'AMD' in names[y]] == [2019,2020], 'omission changed')
    keys = {(y,k) for y in YEARS for k in names[y]}
    origin = {(int(r['year']),r['ticker']):r['kind'] for r in sources}
    require(set(origin)==keys and len(sources)==30, 'source register')
    values = {}
    for row in factors:
        y,k,m = int(row['year']),row['ticker'],int(row['month'])
        v = D(row['price_factor'])
        require((y,k) in keys and 0<=m<=12 and row['day']==dates[y][m], 'wrong mark date or issuer')
        require((y,k,m) not in values and v.is_finite() and v>0 and (m!=0 or v==1), 'duplicate or invalid factor')
        require(row['source']==origin[y,k] and row['source'] in ('month labels', 'dated archive'), 'unknown source')
        values[y,k,m] = v
    require(len(values)==390, 'missing mark')
    annual = {(int(r['year']),r['ticker']):r for r in coverage}
    require(len(coverage)==30 and set(annual)==keys, 'corporate coverage')
    event = lambda r:(int(r['year']),r['ticker'],r['ex_date'],r['pay_date'])
    eligible = {event(r) for r in actions if D(r['cash_per_share'])>0}
    require(len(eligible)==len(yields)==62 and eligible=={event(r) for r in yields}, 'omitted entitlement')
    for y,k in keys:
        require(sum(a==y and b==k for a,b,ex,pay in eligible)==int(annual[y,k]['dividend_count']), 'event count')
    ent = defaultdict(list)
    for r in yields:
        y,k,ex,pay = event(r)
        value = D(r['yield_on_entry'])
        require((y,k) in keys and dates[y][0]<ex<=dates[y][-1] and ex<=pay and ex in calendar, 'invalid cash date')
        require(value.is_finite() and value>0, 'invalid cash yield')
        ent[y,int(ex[5:7])].append((k,pay,value))
    return dates,names,values,ent

def tests(inputs):
    calendar,register,factors,yields,actions,coverage,sources = inputs
    cases = [
        (0,calendar + [calendar[-1]]),
        (1,[dict(register[0], published=register[0]['start'])]+register[1:]),
        (1,register[1:]),
        (2,factors[:-1]),
        (2,[dict(factors[0],day='2015-12-30')]+factors[1:]),
        (2,factors+[factors[0]]),
        (2,[dict(factors[0],price_factor='0')]+factors[1:]),
        (3,yields[1:]),
        (3,[dict(yields[0],pay_date='2016-01-01')]+yields[1:]),
        (4,actions[1:]),
        (5,coverage[1:]),
        (6,sources[1:])]
    for column, replacement in cases:
        bad = list(inputs)
        bad[column] = replacement
        try:
            check_inputs(*bad)
        except ValueError:
            continue
        raise AssertionError('damaged input accepted')
    require(collect([('2025-06-30',D(1)), ('2025-06-29',D(2))],'2025-06-30') == (D(2),[('2025-06-30',D(1))]), 'same-day credit')
    require(size([D(3000)]*3, D(1), CHARGES['standard'])==ONE, 'minimum sale')
    require(size([D(3000)]*3, D(8950), CHARGES['standard'])==ONE, 'minimum remainder')
    require(size([D(3000)]*3, ZERO, CHARGES['high'])==ZERO, 'unneeded sale')
    return len(cases)+4

def collect(outstanding, today):
    paid = sum((v for dt,v in outstanding if dt<today), ZERO)
    return paid, [(dt,v) for dt,v in outstanding if dt>=today]

def size(previous_values, need, rate):
    if not previous_values or need<=EPS:
        return ZERO
    f = min(ONE, (need + len(previous_values)) / ((ONE-rate)*sum(previous_values)))
    if any(min(f*v,(ONE-f)*v)<FLOOR for v in previous_values):
        return ONE
    return f

def run(start, omit, cost, policy, inputs, calendar, calendar_index):
    dates,names,values,ent = inputs
    count,lag = POLICIES[policy]
    rate = CHARGES[cost]
    goal = BILL * count
    key = f'{start}/{omit}/{cost}/{policy}'
    ledger, orders, outstanding = [], [], []
    spend, short, subminimum, subremainder = 0,0,0,0
    cash, wealth, due, fees = START, START, ZERO, ZERO
    settlement = ''
    for year in YEARS:
        spending = year>=start
        if year==start:
            savings = wealth
            start_claims = sum((v for _,v in outstanding),ZERO)
        require(abs(wealth-cash-due-sum((v for _,v in outstanding),ZERO))<EPS, 'annual bridge')
        budget = cash+due
        reserve = min(count,int((budget+EPS)//BILL))*BILL if spending else ZERO
        allocation = (budget-reserve)/3
        entry = (allocation-ONE)/(ONE+rate)
        units = {k:entry for k in names[year] if k!=omit and entry>=FLOOR}
        purchase_fee = len(units)*(ONE+entry*rate)
        cash = budget-len(units)*allocation
        due = ZERO
        require(cash>=reserve-EPS, 'annual reserve underfunded')
        for m in range(1,13):
            day = dates[year][m]
            require(not settlement or settlement<day, 'sale settles too late')
            if m==1:
                require(due==ZERO, 'unnetted December proceeds')
            else:
                cash += due
            due = ZERO
            settlement = ''
            for k,pay,yld in ent[year,m]:
                if k in units:
                    outstanding.append((pay,yld*units[k]))
            incoming,outstanding = collect(outstanding,day)
            cash += incoming
            claims = sum((v for _,v in outstanding),ZERO)
            before = cash
            payment = BILL if spending and before+EPS>=BILL else ZERO
            cash -= payment
            if abs(cash)<EPS:
                cash = ZERO
            require(cash>=0, 'overdrawn')
            spend += int(payment)
            # Conditional sizing is decided before reading current factors on lagged paths.
            mark_day, need, f = '', ZERO, ZERO
            if m==12:
                f = ONE if units else ZERO
            elif spending and units and goal-cash>EPS:
                need = goal-cash
                mark_day = dates[year][m-lag]
                require(not lag or mark_day<day, 'late sizing')
                f = size([u*values[year,k,m-lag] for k,u in units.items()], need, rate)
            require(ZERO<=f<=ONE, 'oversell')
            locked = {k:u*f for k,u in units.items()} if f else {}
            gross_before = sum((u*values[year,k,m] for k,u in units.items()), ZERO)
            sale_cost = ZERO
            if locked:
                lag_days = 3 if day<'2017-09-05' else 2 if day<'2024-05-28' else 1
                settlement = calendar[calendar_index[day]+lag_days]
                require(day<settlement, 'immediate settlement')
                for k,qty in locked.items():
                    gross = qty*values[year,k,m]
                    fee = ONE + gross*rate
                    sale_cost += fee
                    due += gross-fee
                    remain = units[k]-qty
                    require(qty>0 and remain>=0 and gross>fee, 'unfunded sale')
                    if f<ONE:
                        subminimum += gross<FLOOR
                        subremainder += remain*values[year,k,m]<FLOOR
                    orders.append(dict(case=key, day=day, ticker=k, sizing_mark=mark_day,
                                       units_before=str(units[k]), units_sold=str(qty),
                                       share_of_original=str(qty/entry), fraction_sold=str(f),
                                       units_left=str(remain), gross=gross, fee=fee,
                                       net=gross-fee, settlement=settlement))
                    if remain:
                        units[k] = remain
                    else:
                        del units[k]
                if f<ONE and cash+due<goal-EPS:
                    short += 1
            open_gross = sum((u*values[year,k,m] for k,u in units.items()), ZERO)
            exit_fee = len(units)+rate*open_gross
            net = cash+due+claims+open_gross-exit_fee
            gain = net+payment-wealth
            require(abs(net-(before-payment+gross_before+claims-exit_fee-sale_cost))<EPS, 'post-sale reconciliation')
            require(m!=12 or (not units and not exit_fee), 'unliquidated December')
            fees += purchase_fee+sale_cost
            ledger.append(dict(case=key, day=day, spending=int(spending), reserve=reserve if m==1 else '',
                               cash_before_bill=before, paid=payment, cash=cash, claims=claims,
                               dividends=incoming, sizing_mark=mark_day, planned_need=need,
                               fraction_sold=f, sales=len(locked), due=due, settlement=settlement,
                               gross_holding=open_gross, reserved_exit_fee=exit_fee,
                               fees=purchase_fee+sale_cost, net=net, gain=gain))
            wealth = net
            purchase_fee = ZERO
    require(abs(sum(r['gain'] for r in ledger)+START-spend-net)<EPS, 'full accounting')
    deadlines = [r for r in ledger if r['spending']]
    unpaid = [r for r in deadlines if not r['paid']]
    lowest = min(deadlines,key=lambda r:r['cash_before_bill'])
    earned = net+spend-savings
    funded = max(ZERO,min(D(spend),earned))
    used = spend-funded
    require(abs(sum(r['gain'] for r in deadlines)-earned)<EPS, 'spending reconciliation')
    require(len(deadlines)==12*(2026-start) and len(unpaid)+spend//4000==len(deadlines),'bill count')
    require(abs(savings+max(ZERO,earned-spend)-used+min(ZERO,earned)-net)<EPS,'capital reconciliation')
    result = dict(case=key, deadline_count=len(deadlines), bills=spend//4000, paid=spend,
                  misses=len(unpaid), unpaid_bills_usd=4000*len(unpaid),
                  first_missed=unpaid[0]['day'] if unpaid else None,
                  first_shortfall=amount(BILL-unpaid[0]['cash_before_bill']) if unpaid else None,
                  min_available=amount(lowest['cash_before_bill']), min_day=lowest['day'],
                  savings=amount(savings), savings_unpaid_claims=amount(start_claims),
                  net_earned_during_spending=amount(earned), from_earnings=amount(funded), from_capital=amount(used),
                  separate_loss=amount(max(ZERO,-earned)), retained_gains=amount(max(ZERO,earned-spend)),
                  end=amount(net), closing_cash=amount(cash), pending_sales=amount(due),
                  final_settlement=settlement or None, final_claims=amount(claims),
                  savings_change=amount(net-savings), savings_restored=net+EPS>=savings,
                  all_paid_and_restored=(not unpaid and net+EPS>=savings), fees=amount(fees),
                  partial_sale_tickets=sum(r['sales'] for r in ledger if ZERO<r['fraction_sold']<ONE),
                  full_exit_tickets=sum(r['sales'] for r in ledger if r['fraction_sold']==ONE),
                  partial_sale_tickets_below_25=subminimum, remainders_below_25=subremainder,
                  partial_sale_batches_short=short,
                  gain_months_at_least_bill=sum(r['gain']>=BILL for r in deadlines),
                  losing_months=sum(r['gain']<0 for r in deadlines),
                  worst_gain=amount(min(r['gain'] for r in deadlines)))
    return result,ledger,orders

def original_checks(cases, ledgers):
    original = {(r['omit'],r['cost'],r['policy'],r['day']):r for r in read('Months.csv')}
    timings = {(r['quantity_at'],r['cost'],r['day']):r for r in read('TimingLedger.csv')}
    old = read_json('TimingResult.json')
    counts = defaultdict(int)
    for r in ledgers:
        year,omit,cost,policy = r['case'].split('/')
        day = r['day']
        if not r['spending'] or (year=='2021' and policy=='one_close'):
            ref = original[omit,cost,'monthly' if r['spending'] else 'keep',day]
            for field in ('paid','cash','claims','net','gain','fees','sales','dividends','gross_holding','reserved_exit_fee','due'):
                v = ref[field if field!='due' else 'receivable']
                require(abs(D(v)-r[field])<D('1e-8'), f'original differs {day} {field}')
            require(r['settlement']==ref['settlement'], 'original settlement')
            counts['original_month_rows_including_shared_saving_periods']+=1
        if year=='2021' and omit=='none' and policy!='two_lag':
            mode = 'previous' if policy=='one_lag' else 'current'
            ref = timings[mode,cost,day]
            for field in ('cash_before_bill','paid','fraction_sold','due','net'):
                require(abs(D(ref[field])-r[field])<D('1e-8'), f'timing differs {day} {field}')
            require(r['sizing_mark']==ref['sizing_mark'] and r['settlement']==ref['settlement'], 'timing dates')
            counts['timing_rows']+=1
    for (mode,cost) in product(('previous','current'),CHARGES):
        ref = old[mode+'/'+cost]
        comp = cases['2021/none/'+cost+('/one_lag' if mode=='previous' else '/one_close')]
        for field,v in ref.items():
            if field=='first_missed':
                require(v=={'day':comp[field],'shortfall':comp['first_shortfall']}, 'first miss mismatch')
            else:
                require(v==comp['savings' if field=='year_five' else field], 'summary differs '+field)
            counts['timing_summary_fields']+=1
    require(counts['timing_rows']==480, 'timing evidence missing')
    return dict(counts)

def main():
    verify()
    calendar = [r['Date'] for r in read('../../multi_asset/Adjusted.csv')]
    index = {day:i for i,day in enumerate(calendar)}
    register = [r for r in read('../december_three/Register.csv') if int(r['rank'])<=3]
    inputs = (calendar,register,read('Factors.csv'),read('Yields.csv'),read('cash_dates/Action.csv'),
              read('cash_dates/Coverage.csv'),read('Sources.csv'))
    clean = check_inputs(*inputs)
    checks = {'synthetic_challenges':tests(inputs)}
    cases,ledgers,orders = {},[],[]
    for start,omit,cost,policy in product((2021,2022),('none','AMD'),CHARGES,POLICIES):
        result,months,sales = run(start,omit,cost,policy,clean,calendar,index)
        cases[result['case']] = result
        ledgers.extend(months)
        orders.extend(sales)
    require(len(cases)==24 and len(ledgers)==2880, 'comparison coverage')
    checks.update(original_checks(cases,ledgers))
    old = read_json('Summary.json')
    keep = {k:v['end'] for k,v in old.items() if k.endswith('/keep')}
    idle = {str(y):dict(bills=10,paid=40000,end=0,first_miss=clean[0][y][11]) for y in (2021,2022)}
    data = {'checks':checks, 'idle_cash':idle, 'matching_no_spending_end':keep,
            'inputs':{'issuer_years':30, 'distinct_months':120,'factor_rows':len(inputs[2]),
                      'cash_events':len(inputs[3]), 'dated_issuer_years':sum(int(r['dated']) for r in read('Reconcile.csv')),
                      'adjusted_exceptions':old['adjusted_exceptions']}, 'cases':cases}
    files = {'Results.json':json_bytes(data),'Cases.csv':output(list(cases.values())),
             'Months.csv':output(ledgers), 'Reductions.csv':output(orders)}
    verify()
    if (ROOT/'Receipt.json').exists():
        checked(ROOT,'Receipt.json')
    for name,blob in files.items():
        save_new(name,blob)
    print(len(cases),'paths',len(ledgers),'monthly rows',len(orders),'sales',checks)

if __name__=='__main__':
    main()
