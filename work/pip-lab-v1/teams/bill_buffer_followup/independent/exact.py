"""Exact-rational reconstruction. Local files only, Python 3.12 -B."""
import hashlib, json, sys
from collections import Counter,defaultdict
from datetime import datetime,UTC
from fractions import Fraction as Q
from itertools import product
from pathlib import Path

P=Path(__file__).resolve().parent
LAB=P.parents[2]
OLD=LAB/'teams/bill_buffer'
PRE=OLD/'independent'
JAN=LAB/'cash_step'
assert __debug__ and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)

def read(path):
    return json.loads(path.read_bytes())

def put(name,value):
    blob=(json.dumps(value,indent=2,sort_keys=True)+'\n').encode()
    if (P/name).exists():
        assert (P/name).read_bytes()==blob,'Changed '+name
    else:
        with (P/name).open('xb') as f:
            f.write(blob)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(root,hashes):
    for file,digest in hashes.items():
        assert sha(root/file)==digest,'Changed '+file

def guard(freeze=False):
    pinned={x:sha(P/x) for x in ['Plan.md','../Plan.md','exact.py','../../bill_buffer/Receipt.json',
        '../../bill_buffer/independent/Receipt.json','../../../cash_step/Receipt.json']}
    if not freeze:
        assert read(P/'Locked.json')['sha256']==pinned
    verify(OLD,read(OLD/'Receipt.json')['files'])
    verify(PRE,read(PRE/'Receipt.json')['files'])
    verify(JAN,read(JAN/'Receipt.json'))
    verify(LAB,read(JAN/'Freeze.json'))
    if freeze:
        assert not (P/'Locked.json').exists()
        put('Locked.json',{'UTC':datetime.now(UTC).isoformat(),'sha256':pinned})

if __name__=='__main__' and sys.argv[1:]==['lock']:
    guard(True)
    sys.exit()
guard()
sys.path.insert(0,str(PRE))
from review import load_inputs, getrows, fmt, RATES, BILL, check_locks
check_locks()
INPUTS=load_inputs()
dates,names,marks,payouts,settles=INPUTS
december={(r['sale'],r['settlement']) for r in getrows('Settlement.csv') if r['sale'][5:7]=='12'}
assert december=={(d[12],settles[d[12]]) for d in dates.values()}

def receive(pending,when):
    return sum((pending.pop(dt) for dt in sorted(pending) if dt<when), Q())

def redeem(balance,units,ref,rate):
    if not units or balance>=2*BILL:
        return Q()
    amount=(2*BILL-balance+len(ref))/(sum(ref)*(1-rate))
    if min(ref)*min(amount,units-amount)<25:
        return units
    return amount

def replay(start,omit,cost,letters,source=INPUTS):
    ds,roster,factors,events,settlement=source
    rate=RATES[cost]
    cash=net=Q(40000)
    pending=defaultdict(Q)
    prior_sale=Q()
    prior_due=''
    table={}
    for y in range(2016,2026):
        use=letters[int(y>=2022)]
        jan=int(use=='J')
        period=ds[y]
        allocation=period[0] if not jan or y==2016 else settlement[period[0]]
        assert allocation<period[1] and (not prior_due or prior_due<period[1])
        assert not jan or not prior_due or prior_due==allocation
        assert cash+prior_sale+sum(pending.values())==net
        early=receive(pending,allocation)
        assert jan or not early
        budget=cash+prior_sale+early
        prior_sale=Q()
        spending=y>=start
        held=min(2+jan,budget//BILL)*BILL if spending else 0
        third=(budget-held)/3
        q=(third-1)/(1+rate)
        if q<25:
            q=Q()
        active=[k for k in roster[y].values() if k!=omit and q]
        buy_fee=len(active)*(1+rate*q)
        committed=third*len(active)
        assert q*len(active)+buy_fee==committed
        cash=budget-committed
        assert cash>=held
        basis={k:factors[y,k,jan] for k in active}
        original=q
        for m in range(1,13):
            d=period[m]
            assert not prior_due or prior_due<d
            cash+=prior_sale
            prior_sale=Q()
            prior_due=''
            if m>jan and q:
                for k,pay,v in events[y,m]:
                    if k in active:
                        pending[pay]+=q*v/basis[k]
            income=receive(pending,d)
            cash+=income
            before=cash
            paid=BILL if spending and cash>=BILL else 0
            cash-=paid
            assert cash>=0
            n=len(active) if q else 0
            sale=Q()
            ref_day=''
            if m==12:
                sale=q
            elif m>jan and spending and q and cash<2*BILL:
                ref_day=period[m-1]
                assert ref_day<d
                sale=redeem(cash,q,[factors[y,k,m-1]/basis[k] for k in active],rate)
            assert 0<=sale<=q
            prices=[factors[y,k,m]/basis[k] for k in active]
            at_market=sum(prices,Q())
            gross=sale*at_market
            sale_fee=Q()
            if sale:
                sale_fee=n+gross*rate
                prior_sale=gross-sale_fee
                prior_due=settlement[d]
                assert prior_sale>0 and prior_due>d
            left=q-sale
            stake=left*at_market
            exitfee=stake*rate+(n if left else 0)
            claims=sum(pending.values(),Q())
            wealth=cash+claims+prior_sale+stake-exitfee
            assert wealth==before-paid+claims+at_market*q-exitfee-sale_fee
            if jan and m==1:
                assert not sale and stake==q*n
            table[d]=dict(day=d,year=y,month=m,timing=use,allocation=allocation,buy_day=period[jan],
                spending=int(spending),reserve=held if m==1 else '',cash_before_bill=before,cash=cash,
                paid=paid,claims=claims,dividends=income,prior_income=early if m==1 else Q(),
                sizing_mark=ref_day,fraction_sold=sale/q if q else Q(),sales=n if sale else 0,
                due=prior_sale,settlement=prior_due,gross_holding=stake,reserved_exit_fee=exitfee,
                fees=sale_fee+(buy_fee if m==1 else Q()),net=wealth,gain=wealth+paid-net,
                closing_settlement=settlement[d] if m==12 else '',
                sell_cash_at_settlement=cash+prior_sale+sum((v for p,v in pending.items() if p<settlement[d]),Q()),
                budget=budget,committed=committed,buy_fee=buy_fee if m==1 else Q(),
                buys=len(active) if m==1 else 0,purchase=original,partial_short=int(0<sale<q and cash+prior_sale<8000),
                under=sum(sale*f<25 for f in prices) if 0<sale<q else 0,
                small_left=sum(left*f<25 for f in prices) if 0<sale<q else 0)
            net=wealth
            q=left
        assert not q
    return table

def summary(rows,start,end):
    opening=rows[dates[start][0]]
    window=[r for r in rows.values() if start<=r['year']<=end]
    last=window[-1]
    end_day=last['day']
    bills=sum(r['paid'] for r in window)
    failed=[r for r in window if not r['paid']]
    lowest=min(window,key=lambda r:r['cash_before_bill'])
    trough=min(window,key=lambda r:r['net'])
    profit=sum(r['gain'] for r in window)
    used=max(0,min(bills,profit))
    assert profit==last['net']+bills-opening['net']
    assert len(window)==12*(end-start+1)==bills//BILL+len(failed)
    assert sum(r['gain'] for d,r in rows.items() if d<=end_day)+40000==last['net']+bills
    assert last['net']==last['cash']+last['due']+last['claims']
    eligible=[r for d,r in rows.items() if d<=end_day]
    return dict(count=len(window),bills=bills//BILL,paid=bills,misses=len(failed),unpaid=len(failed)*BILL,
        first=failed[0]['day'] if failed else None,gap=fmt(BILL-failed[0]['cash_before_bill']) if failed else None,
        minimum=fmt(lowest['cash_before_bill']),min_day=lowest['day'],low_net=fmt(trough['net']),low_day=trough['day'],
        opening=fmt(opening['net']),opening_claims=fmt(opening['claims']),earned=fmt(profit),
        from_earnings=fmt(used),capital=fmt(bills-used),change=fmt(profit-bills),
        net=fmt(last['net']),cash=fmt(last['cash']),due=fmt(last['due']),claims=fmt(last['claims']),
        settlement=last['closing_settlement'],after=fmt(last['sell_cash_at_settlement']),
        restored=profit>=bills,passed=not failed and profit>=bills,
        below=sum(r['net']<opening['net'] for r in window),losses=sum(r['gain']<0 for r in window),
        hits=sum(r['gain']>=BILL for r in window),worst=fmt(min(r['gain'] for r in window)),
        fees=fmt(sum(r['fees'] for r in eligible)),partial=sum(r['sales'] for r in eligible if r['fraction_sold']<1),
        full=sum(r['sales'] for r in eligible if r['fraction_sold']==1),buys=sum(r['buys'] for r in eligible),
        under=sum(r['under'] for r in eligible),small_left=sum(r['small_left'] for r in eligible),
        partial_short=sum(r['partial_short'] for r in eligible))

def all_paths():
    ledgers={}
    stops={}
    for y,omit,cost,code in product((2021,2022),('none','AMD'),RATES,('DD','JJ','DJ','JD')):
        if y==2021 and code[0]!=code[1]:
            continue
        path=(y,omit,cost,code)
        ledger=ledgers[path]=replay(*path)
        for end in range(y+3,2026):
            stops[path+(end,)]=summary(ledger,y,end)
    assert len(ledgers)==24 and len(stops)==32
    return ledgers,stops

def comparisons(ledgers):
    cnt=Counter()
    for r in getrows(OLD/'Months.csv'):
        year,omit,cost,policy=r['case'].split('/')
        if policy!='two_lag':
            continue
        exact=ledgers[int(year),omit,cost,'DD'][r['day']]
        for field in ('cash_before_bill','cash','paid','claims','dividends','fraction_sold','due','gross_holding','reserved_exit_fee','fees','net','gain'):
            assert fmt(exact[field],14)==r[field],(field,r['case'],r['day'])
        assert exact['sizing_mark']==r['sizing_mark'] and exact['settlement']==r['settlement']
        cnt['original_DD_months']+=1
    for r in getrows(JAN/'Months.csv'):
        if r['mode']!='reinvest':
            continue
        for y in (2021,2022):
            if int(r['year'])>=y:
                continue
            actual=ledgers[y,r['omit'],r['cost'],'JJ'][r['date']]
            for old,new in [('growth_cash','cash'),('awaiting_sale','due'),('awaiting_dividend','claims'),('net','net'),('gain','gain'),('fee','fees')]:
                assert Q(r[old])==Q(fmt(actual[new],9)),(r['date'],old,r[old],fmt(actual[new],9))
            cnt['prior_JJ_saving_months']+=1
    assert cnt==dict(original_DD_months=960,prior_JJ_saving_months=528)
    return cnt

def synthetic():
    p=defaultdict(Q,{'2024-01-01':Q(7),'2024-01-02':Q(9),'2024-01-03':Q(13)})
    assert receive(p,'2024-01-02')==7 and sum(p.values())==22
    assert receive(p,'2024-01-03')==9 and sum(p.values())==13
    assert redeem(Q(7998),Q(10000),[Q(1)]*3,RATES['standard'])==10000
    assert redeem(Q(8000),Q(10000),[Q(1)]*3,RATES['standard'])==0
    artificial=payouts.copy()
    artificial[2016,1]=list(artificial[2016,1])+[('NFLX','2016-01-25',Q(1,10))]
    altered=(dates,names,marks,artificial,settles)
    for regime in ('DD','JJ'):
        base=replay(2022,'none','standard',regime)
        sim=replay(2022,'none','standard',regime,altered)
        assert (base==sim)==(regime=='JJ')
    return 6

def by_name(stops):
    return {'/'.join(map(str,k)):v for k,v in stops.items()}

if __name__=='__main__':
    assert sys.argv[1:]==[]
    trials=synthetic()
    ledgers,stops=all_paths()
    put('Independent.json',by_name(stops))
    stats=comparisons(ledgers)
    put('PriorChecks.json',dict(stats,synthetic_checks=trials))
    print(len(ledgers),'ledgers',len(stops),'endpoints',stats)
