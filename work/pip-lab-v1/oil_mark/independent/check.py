"""PIP-130. Offline, exact rational reconstruction. No operator results read here."""
import csv
import hashlib
import json
import sys
from datetime import date, datetime, timezone
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / 'teams' / 'december_three'
PLAN = HERE.parent / 'Plan.md'
assert __debug__ and sys.version_info[:2] == (3, 12)
FEES = {'standard': F(5, 10000), 'higher': F(20, 10000)}
DATES = ['2015-12-31', '2016-12-30', '2017-12-29', '2018-12-31', '2019-12-31',
         '2020-12-31', '2021-12-31', '2022-12-30', '2023-12-29', '2024-12-31', '2025-12-31']
NAMES = ['NFLX AMZN ATVI', 'NVDA OKE FCX', 'ALGN NRG FSLR', 'AMD ABMD TRIP',
         'AMD LRCX KLAC', 'TSLA ETSY CARR', 'DVN MRO FTNT', 'OXY CEG HES',
         'NVDA META PANW', 'PLTR VST NVDA']
YEARS = range(2016, 2026)
PAYMENTS = [('02-16','03-10',7), ('05-18','06-10',8), ('08-17','09-12',8), ('11-16','12-12',9)]
DIV = sum(F(n,100) for rec, pay, n in PAYMENTS)
assert DIV == F('0.32')
for rec,pay,_ in PAYMENTS:
    assert DATES[6] < '2022-'+rec < '2022-'+pay < DATES[7]
MRO = {'proxy':(F(200,121),F(0)), 'cash':(F(2707,1642),DIV/F('16.42'))}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def table(name):
    with (OLD / (name+'.csv')).open(encoding='utf-8-sig', newline='') as file:
        return list(csv.DictReader(file))

def load():
    assert sha(PLAN) == '6bec9a234582b0fb7af15e9482e3757523860b775826a3eebc1ac4c76d34a716'
    assert sha(OLD/'Receipt.json') == '023d69b095f39004adc50dea348a8aba5d795b39a4b0ff57205c41a92ef7d219'
    for lock in ('Receipt.json', 'ScoreLock.json', 'Freeze.json'):
        for path, expected in json.loads((OLD/lock).read_bytes())['sha256'].items():
            assert sha(OLD/path) == expected, path
    slots = {}
    for block in ('early','middle','recent','first','second'):
        prefix = '' if block in ('first','second') else '../published_leaders/'
        for row in table(prefix+block+'/Outcomes'):
            y, i = int(row['signal_year'])+1, int(row['rank'])
            if i > 3 or row['method']=='missing':
                continue
            assert (y,i) not in slots and NAMES[y-2016].split()[i-1] == row['ticker']
            if row['method'] == 'annual':
                mark = 1+F(row['percent']) / 100
            else:
                assert row['method'] in ('ratio','graph')
                mark = F(row['end']) / F(row['start'])
            assert mark > 0 and row['source'].startswith('https://')
            slots[y,i] = row['ticker'], mark
    assert len(slots) == 30 and slots[2022,2] == ('MRO',F(200,121))
    seen, disputed = set(), set()
    for row in table('Register'):
        y,i = int(row['year']),int(row['rank'])
        if i > 3:
            continue
        t, mark = slots[y,i]
        assert t == row['ticker'] and (y,i) not in seen
        assert [row['start'],row['end']] == DATES[y-2016:y-2014]
        pub = date.fromisoformat(row['published'])
        assert pub.year == y-1 and pub.month == 12 and pub.day <= 29 and row['published'] < row['start']
        assert abs((mark-1)*100 - F(row['pct'])) <= F(1,2*10**9)
        seen.add((y,i))
        if row['disputed']:
            disputed.add(y)
    assert seen == slots.keys() and disputed == {2018,2024}
    return {year: dict(slots[year,i] for i in (1,2,3)) for year in YEARS}

def trade(portfolio, y, budget, rate, variant):
    """The three names each get one third including the entry charge."""
    allocation = F(budget,3)
    notional = (allocation-1)/(1+rate)
    if notional < 25:
        return F(budget),F(0),{}
    assert set(portfolio) == set(NAMES[y-2016].split())
    trades = {}
    for ticker,g in portfolio.items():
        sold, div = MRO[variant] if (y,ticker)==(2022,'MRO') else (g,F(0))
        stock, cash = sold*notional, div*notional
        entry, exit_ = 1+notional*rate, 1+stock*rate
        assert allocation == notional+entry
        if cash:
            shares = notional / F('16.42')
            assert stock == shares*F('27.07') and cash == shares*DIV
            assert exit_ < 1+rate*(stock+cash)
        net = stock+cash-exit_
        assert net > 0
        trades[ticker] = dict(budget=allocation,invested=notional,entry_fee=entry,gross=stock+cash,
                              stock=stock,dividend=cash,exit_fee=exit_,proceeds=net,gain=net-allocation)
    assert len(trades)==3
    fees = sum(x['entry_fee']+x['exit_fee'] for x in trades.values())
    end = sum(x['proceeds'] for x in trades.values())
    assert end == budget + sum(x['gross']-x['invested'] for x in trades.values())-fees
    return end, fees, trades

def reserve(available, floor, bill=4000):
    return min(12, max(0, available-floor)//bill)

def bill_limit(marks, savings, rate, variant):
    # On the branch where all tickets can open, the terminal balance is affine
    # in the monthly bill. A subminimum branch leaves too little to restore savings.
    slope, intercept = F(0), savings
    for y in range(2021,2026):
        factor = sum(s*(1-rate)+c for s,c in
                     (MRO[variant] if t=='MRO' else (g,0) for t,g in marks[y].items()))/3/(1+rate)
        slope, intercept = (slope+12)*factor,(intercept-3)*factor-3
    cap = F(((intercept-savings)*100)//slope, 100)
    def replay(bill):
        balance = savings
        for y in range(2021,2026):
            assert reserve(balance,0,bill)==12
            balance,_,positions = trade(marks[y],y,balance-12*bill,rate,variant)
            assert len(positions)==3
        return balance
    accepted, rejected = replay(cap), replay(cap+F(1,100))
    assert accepted >= savings > rejected
    # A miss of the three-ticket minimum leaves under $79. All later balances
    # decline or remain idle at these bill levels, so that branch cannot qualify.
    assert 3*(1+25*(1+rate)) < 79 < 12*cap < savings
    return dict(monthly=cap,at_limit=accepted,one_cent_more=rejected)

def run(marks, variant, cost, histories):
    rate=FEES[cost]
    assert reserve(F('47999.99999999'),0)==11 and reserve(F('44000'),40000)==1
    assert reserve(F('43999.99999999'),40000)==0
    threshold = 3*(1+25*(1+rate))
    assert trade(marks[2022],2022,threshold-F(1,10**9),rate,variant)[2]=={}
    assert len(trade(marks[2022],2022,threshold,rate,variant)[2])==3
    annual, spending, oil = {}, {}, {}
    def log(table,key,record):
        if variant=='proxy':
            assert key not in histories[table]
            histories[table][key]=record
    for mode in ('fresh','carry'):
        rows={}
        start=F(40000)
        for y in YEARS:
            if mode=='fresh':
                start=F(40000)
            end, fees, trades = trade(marks[y],y,start,rate,variant)
            assert len(trades)==3
            row = dict(open=start,end=end,fees=fees,gain=end-start,hit=int(end-start>=48000),roundtrips=3)
            log('Annual',(cost,mode,str(y)),row)
            for t,r in trades.items():
                log('Positions',(cost,mode,str(y),t),{k:v for k,v in r.items() if k not in ('stock','dividend')})
            if y==2022:
                oil[mode] = trades['MRO']
            rows[y]=row
            start=end
        annual[mode]=rows
    for y in YEARS:
        small, fees, trades = trade(marks[y],y,F(8),rate,variant)
        assert small==8 and not trades and not fees
        log('Eight',(cost,str(y)),dict(end=small,roundtrips=0))
    savings = annual['carry'][2020]['end']
    for policy,floor in (('available',0),('surplus',40000)):
        start=savings
        first=None
        ledger={}
        for y in range(2021,2026):
            n = reserve(start,floor)
            spent=n*4000
            invest=start-spent
            assert invest>=0 and (not n or invest>=floor)
            end,fees,trades=trade(marks[y],y,invest,rate,variant)
            row=dict(savings=savings,open=start,paid=spent,count=n,investable=invest,fees=fees,end=end)
            ledger[y]=row
            log('Bills',(cost,policy,str(y)),row)
            if y==2022:
                oil[policy] = trades['MRO']
            for m in range(1,13):
                month=f'{y}-{m:02d}'
                paid=4000 if m<=n else 0
                if not paid and first is None:
                    first=month
                log('Months',(cost,policy,month),dict(due=4000,paid=paid,remaining_reserve=max(0,n-m)*4000))
            start=end
        count=sum(row['count'] for row in ledger.values())
        spending[policy]=dict(count=count,first_miss=first,paid=4000*count,end=end,restored=end>=savings,
                              principal_intact=end>=40000,ledger=ledger)
    return dict(annual=annual,oil=oil,spending=spending,eight=8,year_one=annual['carry'][2016]['end'],
                fresh_hits=sum(r['hit'] for r in annual['fresh'].values()),
                target_520k=annual['carry'][2025]['end']>=520000,
                bill_limit=bill_limit(marks,savings,rate,variant))

def reconcile(hist):
    fields = 0
    counts={}
    for name, keys in {'Annual':'cost mode year', 'Positions':'cost mode year ticker',
                       'Eight':'cost year', 'Bills':'cost policy year', 'Months':'cost policy month'}.items():
        seen=set()
        for row in table(name):
            if row['rule'] != 'three':
                continue
            key=tuple(row[col] for col in keys.split())
            assert key not in seen
            seen.add(key)
            for col,exact in hist[name][key].items():
                assert abs(F(row[col])-exact) <= F(1,2*10**9), (name,key,col)
                fields+=1
        assert seen==hist[name].keys()
        counts[name]=len(seen)
    return dict(rows=counts,fields=fields,absolute_tolerance='0.0000000005')

def calculate():
    marks = load()
    hist={name:{} for name in ('Annual','Positions','Eight','Bills','Months')}
    result={v:{c:run(marks,v,c,hist) for c in FEES} for v in MRO}
    for c in FEES:
        a,b = result['proxy'][c],result['cash'][c]
        for mode in ('carry','fresh'):
            for y in YEARS:
                if y<2022 or (mode=='fresh' and y!=2022):
                    assert a['annual'][mode][y]==b['annual'][mode][y]
            net_delta=b['oil'][mode]['proceeds'] - a['oil'][mode]['proceeds']
            assert net_delta == b['annual'][mode][2022]['end']-a['annual'][mode][2022]['end']
        assert a['spending']['available']['ledger'][2022]==a['spending']['surplus']['ledger'][2022]
        assert b['spending']['available']['ledger'][2022]==b['spending']['surplus']['ledger'][2022]
    result['original_match']=reconcile(hist)
    result['gross_pct']={v:(sum(pair)-1)*100 for v,pair in MRO.items()}
    result['proxy_rounding_high_pct']=(F(401,241)-1)*100
    return result

def pack(obj):
    return (json.dumps(obj,indent=2,default=lambda x:format(x,'.12f'))+'\n').encode()

if __name__=='__main__':
    raw=pack(calculate())
    target=HERE/'Reconstruction.json'
    seal=HERE/'Seal.json'
    hashes={p.name:sha(p) for p in (Path(__file__),HERE/'Inputs.md',PLAN,OLD/'Receipt.json')}
    hashes[target.name]=hashlib.sha256(raw).hexdigest()
    if sys.argv[1:]==['--seal']:
        assert not target.exists() and not seal.exists()
        with target.open('xb') as f:
            f.write(raw)
        with seal.open('xb') as f:
            f.write(pack({'utc':datetime.now(timezone.utc).isoformat(),'sha256':hashes}))
    else:
        assert sys.argv[1:]==[]
    assert target.read_bytes()==raw and json.loads(seal.read_bytes())['sha256']==hashes
    print('Verified independent reconstruction, archived baseline and seal',hashes[target.name])
