"""PIP-197 independent accounting, based on the archived prices and original standard ledger."""
import calendar
import csv
from datetime import UTC, datetime
from decimal import Decimal, localcontext
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import sys
import zipfile


HERE = Path(__file__).resolve().parent
CASE = HERE.parent
ROOM = CASE.parent / 'price_room'
LAB = CASE.parent.parent
ARCHIVES = LAB.parent / 'pip-leap/architecture'
BTC_DIR = LAB.parent / 'pip-eight-evidence/macro-archive'
PRIOR = 'e041c510f7eeb395db85f1c90c2751820665209e24f14addac60c2632c8822b6'
STUDY = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
PLAN = 'd96e621de2dc7bb612d8498fcd47e265ba8541eb947730fa28701370ca976aa0'
OLDER = CASE.parent/'adaptive_stability'
MONTHS = {'validation': ('2025-08','2025-09','2025-10','2025-11','2025-12','2026-01'),
          'later': ('2026-02','2026-03','2026-04','2026-05','2026-06','2026-07')}
END = {'validation': '2026-02', 'later':'2026-08'}
HOUR = 3600
UNIT = 1_000_000
ORIGINAL = 620_000
LARGE = 3_100 * UNIT
ACCOUNTS = {'small':(8*UNIT,ORIGINAL,820_000),
            'idle':(40_000*UNIT,ORIGINAL,820_000),
            'scaled':(40_000*UNIT,LARGE,4100*UNIT)}
RATES = {'free':(0,0),'lower':(10,310),'standard':(20,3100),'higher':(50,6200)}


def verify(condition, label):
    if not condition:
        raise ValueError(label)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(file, content):
    target = HERE / file
    data = (json.dumps(content,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')
    verify(target.parent == HERE and target.resolve() == target, 'unsafe output')
    if not target.exists():
        with target.open('xb') as sink:
            sink.write(data)
    verify(target.read_bytes() == data, 'saved result changed ' + file)
    return sha(target)


def origin(month):
    return int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())


def month_of(ts):
    return datetime.fromtimestamp(ts,UTC).strftime('%Y-%m')


def inputs():
    verify(sha(CASE/'Freeze.json') == PLAN, 'PIP-197 freeze')
    frozen = read(CASE/'Freeze.json')
    for folder, path in (('design',CASE), ('lab',LAB)):
        for name, expected in frozen[folder].items():
            verify(sha(path/name)==expected, 'changed '+name)
    verify(sha(ROOM/'Receipt.json') == PRIOR, 'PIP-190 receipt')
    receipt = read(ROOM/'Receipt.json')
    for name, expect in receipt['sha256'].items():
        verify(sha(ROOM/name) == expect, 'changed PIP-190 evidence ' + name)
    verify(read(ROOM/'Agreement.json')['mismatches']==0, 'PIP-190 disagreement')
    verify(sha(ROOM/'Freeze.json') == receipt['freeze'], 'PIP-190 sources')
    binding = read(ROOM/'Freeze.json')['lab']
    for name in ('run01/arm-11.json','run01/receipt.json','protocol.json','Study.md',
                 'inputs/majors.bin','inputs/majors.json','teams/skip_ceiling/Bounds.json'):
        verify(sha(LAB/name) == binding[name], 'changed original ' + name)
    protocol = read(LAB/'protocol.json')['data']
    verify(sha(LAB/'protocol.json') == STUDY and protocol['hours'][10] == 24 and
           protocol['arms'][10] == 'Adaptive mix', 'signal identification')
    verify(sha(ARCHIVES/'manifest.json') == read(LAB/'inputs/majors.json')['source'], 'price manifest')


def prices():
    info = read(LAB/'inputs/majors.json')
    packed = (LAB/'inputs/majors.bin').read_bytes()
    row_struct = struct.Struct('<7d')
    verify(len(packed)==len(info['symbols'])*info['hours']*row_struct.size, 'price dimensions')
    metadata = read(ARCHIVES/'manifest.json')['sources']
    manifest = {(r['symbol'],r['month']):r for r in metadata}
    symbols = info['symbols']
    bars = {s:{} for s in symbols}
    files = 0
    for idx, symbol in enumerate(symbols):
        for m in MONTHS['validation']+MONTHS['later']:
            record = manifest[symbol,m]
            filename = symbol+'-1h-'+m+'.zip'
            directory = BTC_DIR if symbol=='BTCUSDT' else ARCHIVES/'archive'
            archive = directory/filename
            verify(record['file']==filename and sha(archive)==record['sha256'] and
                   (directory/(filename+'.CHECKSUM')).read_text('ascii').split()==[record['sha256'],filename],
                   'raw price digest')
            with zipfile.ZipFile(archive) as source:
                verify(source.namelist()==[archive.stem+'.csv'], 'ZIP contents')
                lines = list(csv.reader(io.StringIO(source.read(archive.stem+'.csv').decode('ascii'))))
            year,mon = map(int,m.split('-'))
            verify(len(lines)==24*calendar.monthrange(year,mon)[1]==record['hours']==record['bars'],
                   'hourly coverage')
            for j,line in enumerate(lines):
                ts = origin(m)+HOUR*j
                verify(len(line)==12 and int(line[0])==ts*UNIT and int(line[6])+1==(ts+HOUR)*UNIT,
                       'opening or close clock')
                data = tuple(float(line[k]) for k in (1,2,3,4,7,8,10))
                start = row_struct.size * (idx*info['hours'] + (ts-info['start'])//HOUR)
                verify(row_struct.pack(*data)==packed[start:start+row_struct.size], 'price mismatch')
                op,hi,low,close,vol,count,buy = data
                verify(all(math.isfinite(v) for v in data) and 0<low<=min(close,op)<=max(close,op)<=hi
                       and vol>0 and count>0 and count.is_integer() and 0<=buy<=vol, 'bad bar')
                verify(ts not in bars[symbol], 'duplicate hour')
                bars[symbol][ts] = (op,low)
            files += 1
    return bars, dict(raw_files=files,symbol_hours={s:len(v) for s,v in bars.items()},
                      checked_fields=sum(7*len(v) for v in bars.values()))


def execution(bars, decision, duration=24):
    buy = decision+HOUR
    if buy not in bars:
        return ('canceled',buy,None)
    acquired = bars[buy][0]
    end = buy+duration*HOUR
    for hour in range(buy,end,HOUR):
        if hour not in bars:
            return ('unknown',hour,None)
        op,low = bars[hour]
        if low <= acquired*.85:
            return ('stop',hour,min(.85,op/acquired))
    if end not in bars:
        return ('unknown',end,None)
    return ('time',end,bars[end][0]/acquired)


def before_fixed(stake, rate, ratio):
    return math.floor(stake*((10000-rate)/10000)**2*ratio)-stake


def choices(prices):
    book = read(LAB/'run01/arm-11.json')['books']['majors']
    verify(book['id']==11 and book['label']=='Adaptive mix' and book['duration']==24, 'Round 1 arm')
    previous = read(LAB/'teams/skip_ceiling/Bounds.json')
    with (ROOM/'Sales.csv').open(encoding='ascii',newline='') as source:
        evidence = list(csv.DictReader(source))
    out = {}
    for phase, months in MONTHS.items():
        record, = (r for r in book['outcomes'] if r['phase']==phase and r['scenario']=='standard')
        a,b = origin(months[0]),origin(END[phase])
        verify(ordered_window(record,a,b), 'window boundaries')
        key = 'majors|11|'+phase
        bound = previous[key]
        verify(bound['status']=='COMPLETE' and bound['closed']==124 and bound['scheduled']==124 and
               record['unresolved'] is None and record['n']==124, 'incomplete source calendar')
        other = [s for s in evidence if s['key']==key]
        sales = []
        prior = a-1
        balance = 8*UNIT
        for raw, old, line in zip(record['trades'],bound['rows'],other,strict=True):
            decision, name, entry, exit_time, reason, size, rounded, net, cash = raw
            verify(prior<decision and decision % (6*HOUR)==0 and entry==decision+HOUR and
                   entry+24*HOUR<b and size==ORIGINAL, 'timing or stake')
            status, actual_time, ratio = execution(prices[name],decision)
            verify((status,actual_time)==(reason,exit_time) and ratio is not None and
                   round(ratio,12)==rounded, 'chronology or missing price')
            verify(old[:5]==[decision,name,size,reason,exit_time], 'PIP-187 choice')
            verify((line['key'],int(line['decision']),line['symbol'],int(line['entry']),
                    int(line['sale']),line['reason'],int(line['principal']))==
                   (key,decision,name,entry,exit_time,reason,size), 'PIP-190 calendar')
            op, low = prices[name][exit_time]
            verify([line[field] for field in ('entry_hex','sale_open_hex','sale_low_hex','ratio_hex')]==
                   [n.hex() for n in (prices[name][entry][0],op,low,ratio)], 'PIP-190 price')
            verify(int(line['worse_open'])==int(status=='stop' and ratio<.85), 'opening gap')
            for bp in (0,10,20,50):
                verify(before_fixed(size,bp,ratio)==int(line['base_'+str(bp)]), 'PIP-190 margin')
            check = before_fixed(size,20,ratio)-6200
            verify(net==check==old[5] and before_fixed(size,50,ratio)-12400==old[6], 'PIP-187 checks')
            verify(min(820000,balance//10) >= size+6200, 'Round 1 funding')
            balance += check
            verify(balance==cash, 'Round 1 settlement')
            prior = exit_time
            sales.append(dict(decision=decision, symbol=name, entry=entry, sale=exit_time,
                              reason=reason, raw=ratio, month=month_of(exit_time)))
        verify(len(sales)==124 and balance==8*UNIT + record['net'], 'original sales')
        sol = prices['SOLUSDT']
        verify(all(t in sol for t in range(a+HOUR,b,HOUR)), 'incomplete passive')
        control = sol[b-HOUR][0] / sol[a+HOUR][0]
        verify(before_fixed(ORIGINAL,20,control)-6200==record['hold_sol'], 'Round 1 hold')
        out[phase] = sales, control
    return out


def ordered_window(record,a,b):
    return (origin(record['start'])==a and origin(record['end'])==b and
            record['group']=='majors' and record['bps']==20 and record['fee']==3100)


def credited(stake, q, fee, ratio):
    return math.floor(stake * ((UNIT-q)/UNIT)**2 * ratio) - fee


def netted(events, stake, q, fee):
    return [credited(stake,q,fee,r['raw'])-stake-fee for r in events]


def running(events, amounts, seed, size, ceiling, fee, omitted=frozenset()):
    settled = seed
    high = seed
    draw = 0
    blocked = before = None
    for idx,(raw,change) in enumerate(zip(events,amounts,strict=True)):
        if idx in omitted:
            continue
        if blocked is None and size+2*fee > min(ceiling,settled//10):
            blocked = raw['decision']
            before = settled
        settled += change
        high = max(high,settled)
        draw = max(draw,high-settled)
    return settled, (settled if blocked is None else None), blocked, before, draw


def grouped(events, amounts, months):
    closing = {m:0 for m in months}
    count = dict.fromkeys(months,0)
    for trade,gain in zip(events, amounts, strict=True):
        closing[trade['month']] += gain
        count[trade['month']] += 1
    return closing,count


def select_omission(which, events, amounts, months):
    if which == 'all':
        return set()
    if which == 'sale':
        i = max(range(len(events)),key=amounts.__getitem__)
        return {i} if amounts[i]>0 else set()
    verify(which=='month','invalid exclusion')
    by_month,_ = grouped(events, amounts, months)
    m = max(months,key=by_month.__getitem__)
    if by_month[m] <= 0:
        return set()
    return {i for i,e in enumerate(events) if e['month']==m}


def ceiling_for(phase_months, events, size, starting_q, fee, which):
    def at(q):
        changes = netted(events,size,q,fee)
        cut = select_omission(which,events,changes,phase_months)
        return sum(g for i,g in enumerate(changes) if i not in cut)
    if at(starting_q)<=0:
        return None
    q = starting_q
    # Build the maximum allowable increase one binary place at a time.
    step = 1 << (UNIT - starting_q).bit_length()
    while step:
        if q+step<=UNIT and at(q+step)>0:
            q += step
        step //= 2
    verify(q<UNIT and at(q)>0 and at(q+1)<=0, 'one-tick proof')
    return q


def monthly_rate(seed, ended):
    verify(seed>0 and ended>0,'nonpositive equivalent')
    with localcontext() as arithmetic:
        arithmetic.prec = 50
        ratio = Decimal(ended)/Decimal(seed)
        monthly = ratio ** (Decimal(1)/Decimal(6)) - 1
        verify(abs((1+monthly)**6-ratio)<Decimal('1e-45'), 'equivalent root')
        return float(monthly)


def percent_exceeded(change,basis):
    return change*100 > basis


def periods(identity, events, amounts, months, seed, principal, fee):
    gains, counts = grouped(events,amounts,months)
    by_month = []
    equity = liquid = seed
    for m in months:
        num_buys = sum(month_of(t['entry'])==m for t in events)
        debits = num_buys*(principal+fee)
        proceeds = sum(g+principal+fee for e,g in zip(events,amounts,strict=True) if e['month']==m)
        liquid += proceeds-debits
        pending = sum(principal+fee for e in events if month_of(e['entry'])<=m<e['month'])
        end = equity + gains[m]
        verify(end==liquid+pending and pending in (0, principal+fee), 'carry accounting')
        by_month.append(dict(**identity,month=m,opening=equity,n=counts[m],net=gains[m],
                             end=end,debits=debits,credits=proceeds,cash_end=liquid,open_cost=pending))
        equity = end
    verify(liquid==seed+sum(amounts), 'unliquidated cash')
    return by_month


def case_info(identity, events, hold):
    months = MONTHS[identity['window']]
    seed,size,limit = ACCOUNTS[identity['case']]
    bp,fee = RATES[identity['rate']]
    q = bp*100
    values = netted(events,size,q,fee)
    no_fee = netted(events,size,q,0)
    price_only = netted(events,size,0,0)
    sol = credited(size,q,fee,hold)-size-fee
    verify(size+2*fee<=min(seed//10,limit), 'passive funding')
    verify(all(before_fixed(size,bp,e['raw'])-2*fee==v for e,v in zip(events,values,strict=True)),
           'bp formula')
    net = sum(values)
    n = len(events)
    end, accepted, first, prior, draw = running(events,values,seed,size,limit,fee)
    monthly = periods(identity,events,values,months,seed,size,fee)
    debits = sum(m['debits'] for m in monthly)
    credits = sum(m['credits'] for m in monthly)
    verify(debits==n*(size+fee) and credits==sum(credited(size,q,fee,t['raw']) for t in events)
           and credits-debits==net==end-seed, 'cash flow')
    highest = max(monthly,key=lambda r:r['net'])
    omitted = {}
    for mode in ('all','sale','month','literal_month'):
        if mode == 'literal_month':
            missing = {i for i,e in enumerate(events) if e['month']==highest['month']}
        else:
            missing = select_omission(mode,events,values,months)
        final,funded,blocked,before,fall = running(events,values,seed,size,limit,fee,missing)
        remainder = n-len(missing)
        gain = final-seed
        verify(gain+sum(values[i] for i in missing)==net, 'removal reconciliation')
        omitted[mode] = dict(n=remainder,net=gain,removed=net-gain,above_cash=gain>0,above_sol=gain>sol,
                             meets_count=remainder>=100,budget_end=funded,first_block=blocked,
                             before_block=before,draw=fall,first_removed=events[min(missing)]['decision']
                             if missing else None)
    original,del_sale,del_month = (omitted[k] for k in ('all','sale','month'))
    verify(original['net']==net and del_sale['removed']==max(0,max(values)) and
           del_month['removed']==max(0,highest['net']), 'positive removal')
    passes = [m for m in monthly if percent_exceeded(m['net'],m['opening'])]
    equal = [m for m in monthly if m['net']*100==m['opening']]
    initial = [m for m in monthly if percent_exceeded(m['net'],seed)]
    account = dict(**identity,start=seed,principal=size,ceiling=limit,n=n,
                   gross=sum(price_only),proportional_only=sum(no_fee),
                   fixed_only=sum(price_only)-2*n*fee,net=net,debits=debits,
                   credits=credits,wins=sum(v>0 for v in values),
                   stops=sum(e['reason']=='stop' for e in events),draw=draw,sol=sol,
                   budget_end=accepted,first_block=first,best_sale=del_sale['removed'],
                   no_sale_net=del_sale['net'],no_sale_n=del_sale['n'],best_month=del_month['removed'],
                   no_month_net=del_month['net'],no_month_n=del_month['n'],above_one=len(passes),
                   above_fixed=len(initial),positive_months=sum(m['net']>0 for m in monthly),
                   negative_months=sum(m['net']<0 for m in monthly),
                   at_least_ten_thousand=sum(m['net']>=10_000*UNIT for m in monthly))
    detail = dict(**identity,original_caps_allow_size=(size<=ORIGINAL and size+2*fee<=820000),
                  funded=accepted is not None,fixed_total=2*n*fee,proportional_total=sum(price_only)-sum(no_fee),
                  arithmetic_end=end,first_block_cash=prior,removed=omitted,highest_month=highest['month'],
                  actual_fraction=net/seed,monthly_equivalent=monthly_rate(seed,end),
                  flat_months=sum(m['net']==0 for m in monthly),equal_one=len(equal),
                  equal_fixed=sum(100*m['net']==seed for m in monthly),
                  every_one=accepted is not None and len(passes)+len(equal)==len(months),
                  meets_six_month_target=end*100**6>=seed*101**6,
                  monthly_fractions=[m['net']/m['opening'] for m in monthly],
                  ten_thousand_months=[m['month'] for m in monthly if m['net']>=10_000*UNIT],
                  no_sale_symbol=events[values.index(max(values))]['symbol'] if max(values)>0 else None)
    verify(account['net']==account['gross']-detail['fixed_total']-detail['proportional_total'],
           'cost decomposition')
    records = [dict(**identity,decision=e['decision'],symbol=e['symbol'],entry=e['entry'],sale=e['sale'],
                    reason=e['reason'],base=base,principal=size,debit=size+fee,credit=size+fee+pnl,net=pnl)
               for e,base,pnl in zip(events,no_fee,values,strict=True)]
    return account, detail, monthly, records


def trial(identity,events,mode,price):
    seed,size,limit = ACCOUNTS[identity['case']]
    _,fee = RATES[identity['rate']]
    values = netted(events,size,price,fee)
    missing = select_omission(mode,events,values,MONTHS[identity['window']])
    end,funded,blocked,previous,_ = running(events,values,seed,size,limit,fee,missing)
    return dict(net=end-seed,n=len(events)-len(missing),budget_end=funded,
                first_block=blocked,before_block=previous,
                first_removed=events[min(missing)]['decision'] if missing else None)


def sensitivity(identity,events,mode):
    bp,f = RATES[identity['rate']]
    _,sz,_ = ACCOUNTS[identity['case']]
    step = bp*100
    cap = ceiling_for(MONTHS[identity['window']],events,sz,step,f,mode)
    failed = step if cap is None else cap+1
    high = trial(identity,events,mode,cap) if cap is not None else None
    low = trial(identity,events,mode,failed)
    verify(low['net']<=0 and (high is None or high['net']>0), 'threshold boundary')
    result = dict(**identity,mode=mode,original_q=step,cap_q=cap,
                  extra_q=None if cap is None else cap-step,at_cap=None if high is None else high['net'],
                  fail_q=failed,at_failure=low['net'])
    trace = dict(**identity,mode=mode,passing=high,failing=low)
    return result, trace


def joint(tape,rows):
    cases = []
    for case in ACCOUNTS:
        for rate in RATES:
            for mode in ('all','sale','month'):
                pair = [r for r in rows if (r['case'],r['rate'],r['mode'])==(case,rate,mode)]
                verify(len(pair)==2, 'paired periods')
                extra = None if any(r['extra_q'] is None for r in pair) else min(r['extra_q'] for r in pair)
                outcomes = {}
                checks = []
                for w in MONTHS:
                    ident = dict(window=w,case=case,rate=rate)
                    values = tape[w][0]
                    base = trial(ident,values,mode,RATES[rate][0]*100)
                    upper = None if extra is None else trial(ident,values,mode,RATES[rate][0]*100+extra)
                    outcomes[w] = dict(initial=base,common_cap=upper)
                    checks.append(base['budget_end'] is not None and upper is not None and
                                  upper['net']>0 and upper['budget_end'] is not None)
                cases.append(dict(case=case,rate=rate,mode=mode,extra_q=extra,
                                  limits_funded=all(checks),outcomes=outcomes))
    return cases


def legacy(rows, months, detail, trades):
    def csvrows(file):
        with file.open(encoding='ascii', newline='') as stream:
            return list(csv.DictReader(stream))
    older = read(OLDER/'Results.json')
    matched = csvrows(OLDER/'Matched.csv')
    previous = csvrows(OLDER/'Monthly.csv')
    grid = csvrows(ROOM/'Grid.csv')
    count = {'PIP190_cost_cases':0,'PIP191_months':0,'PIP191_price_rows':0,'PIP191_summaries':0}
    for r,d in zip(rows,detail,strict=True):
        if r['case']!='small':
            continue
        w,rate = r['window'],r['rate']
        key = f'majors|11|{w}'
        old, = (one for one in grid if one['key']==key and (int(one['bp']),int(one['f']))==RATES[rate])
        for k, ref in (('n','n'),('proportional_only','base'),('net','net'),('sol','sol'),
                       ('best_sale','best'),('no_sale_n','trim_n'),('no_sale_net','trim_net'),
                       ('wins','wins'),('debits','debits'),('credits','credits'),
                       ('budget_end','funded_cash'),('first_block','first_block')):
            verify(r[k]==(int(old[ref]) if old[ref] else None), 'PIP-190 '+k)
        count['PIP190_cost_cases'] += 1
        if rate not in ('lower','standard'):
            continue
        historical = older[w][rate]
        for k in ('n','gross','net','sol','positive_months','negative_months','debits','credits','wins'):
            verify(r[k]==historical[k], 'PIP-191 '+k)
        verify(r['draw']==historical['drawdown']['largest_amount']['fall'] and
               d['highest_month']==historical['best_month'], 'PIP-191 concentration')
        for k,old_k in (('sale','sale'),('literal_month','month')):
            hist = historical['omissions'][old_k]
            verify(d['removed'][k]['net']==hist['arithmetic_net'] and d['removed'][k]['n']==hist['sales'],
                   'PIP-191 omissions')
        count['PIP191_summaries'] += 1
        def identity(e):
            return (e['window'],e['case'],e['rate'])==(w,'small',rate)
        for current in filter(identity,months):
            comparison, = (p for p in previous if (p['window'],p['scenario'],p['sale_month'])==
                           (w,rate,current['month']))
            for field,other in (('opening','settled_at_start'),('end','settled_at_end'),('net','net'),
                                ('n','sales'),('debits','entry_debits'),('credits','sale_credits'),
                                ('cash_end','free_cash_end'),('open_cost','cost_still_open')):
                verify(current[field]==int(comparison[other]), 'PIP-191 monthly '+field)
            count['PIP191_months'] += 1
        cumulative = 8*UNIT
        schedule = [m for m in matched if m['key']==key]
        for new,prior in zip(filter(identity,trades),schedule,strict=True):
            cumulative += new['net']
            verify([str(new[k]) for k in ('decision','entry','sale','symbol','reason')]==
                   [prior[k] for k in ('decision','entry','sale','symbol','reason')], 'PIP-191 choice')
            verify(new['net']==int(prior[rate]) and cumulative==int(prior[rate+'_balance']) and
                   new['debit']==int(prior[rate+'_debit']) and new['credit']==int(prior[rate+'_credit']),
                   'PIP-191 signed money')
            count['PIP191_price_rows'] += 1
    verify(count=={'PIP190_cost_cases':8,'PIP191_months':24,'PIP191_price_rows':496,'PIP191_summaries':4},
           'prior counts')
    return count


def bridge(accounts):
    results = []
    for w in MONTHS:
        for rate, (bps,fee) in RATES.items():
            subset = {a['case']: a for a in accounts if a['window']==w and a['rate']==rate}
            compact, idle, big = (subset[c] for c in ('small','idle','scaled'))
            verify(all(compact[k]==idle[k] for k in
                       ('gross','net','wins','sol','debits','credits','draw','best_sale','best_month')),
                   'extra cash changed fixed-ticket arithmetic')
            factor = LARGE//ORIGINAL
            fee_saving = (factor-1)*2*big['n']*fee
            floor_residual = big['proportional_only']-factor*compact['proportional_only']
            verify(factor*compact['net']+fee_saving+floor_residual==big['net'],
                   'scale bridge')
            results.append(dict(window=w,rate=rate,factor=factor,small_net=compact['net'],
                                idle_net=idle['net'],scaled_net=big['net'],
                                fixed_saved=fee_saving,floor_residual=floor_residual))
    return results


def score():
    bars, source = prices()
    schedules = choices(bars)
    outcomes, details, dates, records, stress, traces, calendar_rows = [],[],[],[],[],[],[]
    for window, (schedule, sol) in schedules.items():
        for book in schedule:
            calendar_rows.append(dict(window=window,ratio_hex=book['raw'].hex(),
                                      **{k:book[k] for k in ('decision','symbol','entry','sale','reason')}))
        for case in ACCOUNTS:
            for rate in RATES:
                identity = dict(window=window,case=case,rate=rate)
                row, info, period, trades = case_info(identity,schedule,sol)
                outcomes.append(row)
                details.append(info)
                dates.extend(period)
                records.extend(trades)
                for mode in ('all','sale','month'):
                    check, evidence = sensitivity(identity,schedule,mode)
                    verify((check['cap_q'] is not None)==(info['removed'][mode]['net']>0),
                           'threshold base sign')
                    stress.append(check)
                    traces.append(evidence)
    source.update(legacy(outcomes,dates,details,records))
    return {'Original.json':calendar_rows,'Accounts.json':outcomes,'Monthly.json':dates,
            'Slippage.json':stress,'Details.json':details,'Tolerance.json':traces,
            'Sales.json':records,'Bridge.json':bridge(outcomes),'Prices.json':source,
            'Common.json':joint(schedules,stress)}


def synthetic():
    passed = []
    def check(name, condition):
        verify(condition, name)
        passed.append(name)
    prices = {h*HOUR:(100.,95.) for h in range(26)}
    prices[0]=(80.,50.)
    prices[25*HOUR]=(105.,55.)
    check('delayed entry and exit-hour low ignored', execution(prices,0)==('time',25*HOUR,1.05))
    check('stop touch in entry hour',execution({**prices,HOUR:(100.,85.)},0)==('stop',HOUR,.85))
    check('gap below stop',execution({**prices,HOUR*7:(75.,70.)},0)==('stop',HOUR*7,.75))
    for t,expected in ((1,'canceled'),(13,'unknown'),(25,'unknown')):
        bars=prices.copy()
        del bars[t*HOUR]
        check('missing hour '+str(t),execution(bars,0)==(expected,t*HOUR,None))
    check('strict monthly target',not percent_exceeded(400*UNIT,40000*UNIT) and
          percent_exceeded(400*UNIT+1,40000*UNIT) and not percent_exceeded(400*UNIT-1,40000*UNIT))
    check('one percent equivalent',abs(monthly_rate(100**6,101**6)-.01)<1e-15)
    check('zero return',monthly_rate(8,8)==0)
    events=[dict(decision=HOUR),dict(decision=2*HOUR)]
    check('large order cannot fit legacy caps',running(events,[1,1],40_000*UNIT,LARGE,820000,3100)[2]==HOUR)
    check('scaled cap fits whole order',running(events,[1,1],*ACCOUNTS['scaled'],6200)[1]==40_000*UNIT+2)
    check('fee allowance exact funding',running(events,[0,0],6324000,ORIGINAL,820000,6200)[2] is None)
    check('future money cannot fund prior trade',running(events,[-1,10*UNIT],6324000,ORIGINAL,820000,6200)[2]==2*HOUR)
    check('settled drop after a high',running(events,[100,-150],*ACCOUNTS['small'],0)[4]==150)
    a,b='2026-01','2026-02'
    boundary = origin(b)
    lot = dict(entry=boundary-HOUR,sale=boundary,month=b)
    rows = periods({},[lot],[700],(a,b),8*UNIT,ORIGINAL,3100)
    check('cross-month debit remains open',rows[0]['end']==8*UNIT and rows[0]['cash_end']==7376900
          and rows[0]['open_cost']==623100 and rows[1]['net']==700 and rows[1]['cash_end']==8000700)
    trial_rows = [dict(month=a,raw=1.0002),dict(month=a,raw=1.0002),dict(month=b,raw=1.0003)]
    check('earliest top sale', select_omission('sale',trial_rows,[2,2,1],(a,b))=={0})
    check('earliest top month',select_omission('month',trial_rows,[2,2,4],(a,b))=={0,1})
    check('retarget largest month',select_omission('month',trial_rows,[1,1,3],(a,b))=={2})
    check('do not improve losses by removing them',not select_omission('month',trial_rows,[-2,-1,-1],(a,b)))
    check('no positive winner to drop',not select_omission('sale',trial_rows,[0,-1,0],(a,b)))
    p = 1.123456789
    small = credited(ORIGINAL,2000,3100,p)-ORIGINAL-3100
    big = credited(LARGE,2000,3100,p)-LARGE-3100
    residue = big-5000*small-4999*6200
    check('scale fixed charges only once',0<=residue<5000)
    # Direct enumeration against the independent bitwise search, with moving omissions.
    comparisons=0
    for ticket in (ORIGINAL, LARGE):
        for fee in (0,10,150):
            for mode in ('all','sale','month'):
                for base in (0,10,90,160):
                    valid=[]
                    for price in range(base,301):
                        v = [math.floor(ticket*((UNIT-price)/UNIT)**2*x['raw'])-ticket-2*fee for x in trial_rows]
                        if mode=='all':
                            changes = [sum(v)]
                        elif mode=='sale':
                            changes = [sum(v)]+[sum(v)-x for x in v]
                        else:
                            changes = [sum(v),v[0]+v[1],v[2]]
                        if min(changes)>0:
                            valid.append(price)
                    check_limit = ceiling_for((a,b), trial_rows,ticket,base,fee,mode)
                    verify(check_limit==max(valid,default=None), 'slippage proof')
                    comparisons += 1
    return dict(cases=passed,threshold_comparisons=comparisons)


def main():
    verify(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated
           and sys.flags.no_site, 'Python 3.12 -B -I -S')
    verify(sys.argv[1:] in (['test'],['seal'],['run']), 'choose test, seal or run')
    inputs()
    tests = synthetic()
    print('Passed',len(tests['cases']),'synthetic tests and',tests['threshold_comparisons'],'threshold checks')
    if sys.argv[1]=='test':
        return
    stamps = {f:sha(HERE/f) for f in ('../Freeze.json','Method.md','audit.py',
                                    'preflight/original.py','preflight/Failure.json','preflight/Correction.json')}
    code = HERE/'Code.json'
    if sys.argv[1]=='seal' and not code.exists():
        save('Code.json',dict(utc=datetime.now(UTC).isoformat(),sha256=stamps,fixtures=tests))
    verify(read(code)['sha256']==stamps and read(code)['fixtures']==tests, 'unsealed code')
    if sys.argv[1]=='seal':
        print('Sealed',sha(code))
        return
    tables = score()
    receipts = {filename:save(filename,values) for filename,values in tables.items()}
    receipts['Code.json'] = sha(code)
    counts = {k:len(v) for k,v in tables.items() if isinstance(v,list)}
    print('Receipt',save('Receipt.json',dict(sha256=receipts,rows=counts)))
    print(counts)


if __name__=='__main__':
    main()
