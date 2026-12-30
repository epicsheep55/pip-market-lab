"""Independent PIP-130 ledger. No lead scoring code is imported."""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal as D, getcontext
from itertools import product
from pathlib import Path
import csv, hashlib, json, sys

assert sys.version_info[:2] == (3, 12) and __debug__
getcontext().prec = 55
HERE = Path(__file__).resolve().parent
RUN = HERE.parent
LAB = HERE.parents[2]
PRIOR = LAB / 'teams/december_three/Register.csv'
DAILY = LAB / 'multi_asset/Daily.parquet'
CAL = LAB / 'multi_asset/Adjusted.csv'
FACTORS = RUN / 'Factors.csv'
YIELDS = RUN / 'Yields.csv'
ACTIONS = RUN / 'cash_dates/Action.csv'
COMMON = [HERE/'ReviewPlan.md', Path(__file__), RUN/'Plan.md', CAL, DAILY, PRIOR]
START, BILL, MINIMUM = D(40000), D(4000), D(25)
RATES = {'standard':D('.0005'), 'high': D('.0020')}
ZERO, ONE = D(0), D(1)
SMALL = D('1e-32')
CENT_TOL = D('.005001')
YEARS = range(2016, 2026)
MONTHS = range(1, 13)
DATES = {}
HELD = defaultdict(list)
PREVIOUS = {}

def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def output(name, data):
    dest = HERE / name
    text = json.dumps(data, indent=2, ensure_ascii=False, default=str) + '\n'
    if dest.exists():
        assert dest.read_text(encoding='utf8') == text, f'Result differs from existing {name}'
    else:
        dest.write_text(text, encoding='utf8', newline='\n')

def receipt(which, freeze):
    files = list(COMMON)
    if which == 'conditional':
        files += [FACTORS, YIELDS, ACTIONS]
    else:
        assert which == 'local'
    hashes = {str(p.relative_to(LAB).as_posix()):fingerprint(p) for p in files}
    dest = HERE / (which.title() + 'Lock.json')
    if freeze and not dest.exists():
        output(dest.name, {'locked_utc':datetime.now(timezone.utc).isoformat(), 'sha256':hashes})
    locked = json.loads(dest.read_text(encoding='utf8'))
    assert hashes == locked['sha256'], 'Data or code changed since freeze'
    print('Verified', dest.name)

assert fingerprint(RUN/'Plan.md') == '64f05c1f88203e9f0e844bb964950b459ef342262b1f15f2db456d55489e8812'
assert fingerprint(DAILY) == '89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b'
assert fingerprint(PRIOR) == 'e05e7fd2db290323ebe5047ee4b8cd30b9635c035f0b2164f7517732cd4797ea'
assert fingerprint(CAL) == '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
SESSIONS = [r['Date'] for r in rows(CAL)]
assert sorted(set(SESSIONS)) == SESSIONS
for day in SESSIONS:
    d = date.fromisoformat(day)
    DATES[d.year, d.month] = day
for y in YEARS:
    DATES[y,0] = DATES[y-1,12]
for row in rows(PRIOR):
    if int(row['rank']) > 3:
        continue
    y, s = int(row['year']), row['ticker']
    assert row['published'] < row['start'] == DATES[y,0] and row['end'] == DATES[y,12]
    assert (y,s) not in PREVIOUS
    HELD[y].append(s)
    PREVIOUS[y,s] = D(row['low_pct'])-D('.25'), D(row['high_pct'])+D('.25')
assert set(HELD) == set(YEARS) and all(len(b) == 3 for b in HELD.values())

def settlement(day):
    wait = 3 if day < '2017-09-05' else 2 if day < '2024-05-28' else 1
    return SESSIONS[bisect_right(SESSIONS,day)+wait-1]

def fmt(x):
    return str(x.quantize(D('.01')))

def period(ledger):
    peak = START
    drawdown = ZERO
    drawdate = None
    for x in ledger:
        peak = max(peak,x['net'])
        drop = ONE - x['net']/peak
        if drop > drawdown:
            drawdown, drawdate = drop, x['day']
    worst = min(ledger,key=lambda r:r['gain'])
    return dict(end=fmt(ledger[-1]['net']), losses=sum(x['gain']<0 for x in ledger),
                at_least_4000=sum(x['gain']>=BILL for x in ledger),
                worst_day=worst['day'],worst=fmt(worst['gain']),
                drawdown_pct=fmt(100*drawdown), trough=drawdate)

def local():
    sys.path.insert(0, str(LAB/'multi_asset/vendor'))
    import duckdb
    db = duckdb.connect(':memory:')
    basket = HELD[2024]
    assert basket == ['NVDA','META','PANW']
    data = db.execute('select cast("Date" as date),NVDA,META,PANW from read_parquet(?) '
                      'where "Date" between ? and ? order by 1',
                      [str(DAILY),DATES[2024,0],DATES[2024,12]]).fetchall()
    db.close()
    assert [d[0].isoformat() for d in data] == [
        t for t in SESSIONS if DATES[2024,0]<=t<=DATES[2024,12]]
    ratios = {day.isoformat(): [D(str(v))/D(str(v0)) for v,v0 in zip(vals,data[0][1:],strict=True)]
              for day,*vals in data}
    assert all(v.is_finite() and v>0 for a in ratios.values() for v in a)
    results = {}
    for label,rate in RATES.items():
        budget = (START/3 - ONE) / (ONE+rate)
        prev = START
        ledger = []
        for m in MONTHS:
            day = DATES[2024,m]
            net = sum((budget*r*(ONE-rate)-ONE for r in ratios[day]),ZERO)
            ledger.append({'day':day,'net':net,'gain':net-prev})
            prev = net
        results[label] = {**period(ledger),'months':[
            dict(day=z['day'],net=fmt(z['net']),gain=fmt(z['gain'])) for z in ledger]}
    results['annual_flags'] = [s for s,f in zip(basket,ratios[DATES[2024,12]],strict=True)
        if not PREVIOUS[2024,s][0] <= 100*(f-ONE) <= PREVIOUS[2024,s][1]]
    output('Local.json',results)
    print('Local', {k:v['end'] for k,v in results.items() if k in RATES})

def extract(factors, yields, actions):
    price = {}
    payouts = defaultdict(list)
    for r in factors:
        y, s, m = int(r['year']), r['ticker'], int(r['month'])
        k = y,s,m
        assert (y,s) in PREVIOUS and 0<=m<=12 and k not in price
        assert DATES[y,m] == r['day'] and r['source'].strip()
        value = D(r['price_factor'])
        assert value.is_finite() and value>0 and (m!=0 or value==1)
        price[k] = value
    assert len(price) == 390
    def event(r):
        return int(r['year']),r['ticker'],r['ex_date'],r['pay_date']
    checks = Counter(event(r) for r in actions if D(r['cash_per_share'])>0)
    assert checks and set(checks.values()) == {1}
    assert checks == Counter(event(r) for r in yields)
    for r in yields:
        y,s,ex,pay = event(r)
        assert (y,s) in PREVIOUS and DATES[y,0] < ex <= DATES[y,12]
        assert ex in SESSIONS and date.fromisoformat(pay) >= date.fromisoformat(ex)
        v = D(r['yield_on_entry'])
        assert v.is_finite() and v>0
        payouts[y,int(ex[5:7])].append((s,pay,v))
    return price, payouts

def test_guards(factors, yields, actions):
    for changed in [
        (factors[1:],yields), (factors+[factors[2]],yields),
        ([dict(factors[0],price_factor='0')]+factors[1:],yields),
        ([dict(factors[0],day='2015-12-30')]+factors[1:],yields),
        (factors,yields[1:]), (factors,yields+[yields[0]]),
        (factors,[dict(yields[0],pay_date='2026-01-01')]+yields[1:])
    ]:
        try:
            extract(*changed,actions)
        except AssertionError:
            continue
        raise AssertionError('Missing, malformed, duplicate or mistimed input was accepted')
    assert settlement('2016-12-30')=='2017-01-05'
    assert settlement('2022-12-30')=='2023-01-04'
    assert settlement('2025-12-31')=='2026-01-02'

def history(prices, dividends, excluded, rate, mode):
    # Cash flow events and the marked ledger are derived independently of each other.
    cash, prev = START, START
    payments = []
    sales_due = []
    results = []
    for y in YEARS:
        active = [s for s in HELD[y] if s!=excluded]
        # December equity sales can offset purchase obligations on the same settlement date.
        receipt = sum((x for _,x in sales_due),ZERO)
        assert all(d==settlement(DATES[y,0]) for d,x in sales_due)
        available = cash+receipt
        n_reserve = {'keep':0, 'monthly':1, 'annual':12}[mode] if y>=2021 else 0
        reserve = min(available//BILL,n_reserve)*BILL
        allocation = (available-reserve)/3
        position = (allocation-ONE)/(ONE+rate)
        units = {s:position for s in active} if position>=MINIMUM else {}
        entry_fee = sum((ONE+rate*x for x in units.values()),ZERO)
        trade_amount = sum(units.values(),ZERO)+entry_fee
        assert trade_amount <= available-reserve+SMALL
        if trade_amount:
            sales_due.append((settlement(DATES[y,0]),-trade_amount))
        for m in MONTHS:
            day = DATES[y,m]
            # Accrue the dividend on outstanding entry dollars before any month-end sale.
            for s,pay,yield0 in dividends.get((y,m),[]):
                if s in units:
                    payments.append((pay,units[s]*yield0))
            assert all(d < day for d,x in sales_due)
            cash += sum((v for d,v in sales_due),ZERO)
            sales_due.clear()
            cash += sum((v for d,v in payments if d < day),ZERO)
            payments = [(d,v) for d,v in payments if d>=day]
            assert cash>=-SMALL
            claim = sum((v for d,v in payments),ZERO)
            paid = BILL if mode!='keep' and y>=2021 and cash+SMALL>=BILL else ZERO
            cash -= paid
            if abs(cash)<SMALL:
                cash=ZERO
            assert cash>=0
            holdings = {s:q*prices[y,s,m] for s,q in units.items()}
            gross = sum(holdings.values(),ZERO)
            n = len(holdings)
            fraction = ZERO
            if n and m==12:
                fraction=ONE
            elif n and mode=='monthly' and y>=2021 and cash+SMALL<BILL:
                fraction = (BILL-cash+n)/(gross*(ONE-rate))
                if any(min(fraction*v,(ONE-fraction)*v) < MINIMUM for v in holdings.values()):
                    fraction = ONE
            fees = entry_fee if m==1 else ZERO
            sales = 0
            original_mark = cash+claim+gross*(ONE-rate)-n
            if fraction:
                sales=n
                fees += fraction*gross*rate+n
                proceeds=fraction*gross*(ONE-rate)-n
                assert proceeds>=0
                sales_due.append((settlement(day),proceeds))
                if fraction==ONE:
                    units={}
                else:
                    units = {s:q*(ONE-fraction) for s,q in units.items()}
                    assert abs(cash+proceeds-BILL)<SMALL
            stub = sum((v for _,v in sales_due),ZERO)
            marked = sum((q*prices[y,s,m]*(ONE-rate)-ONE for s,q in units.items()),ZERO)
            net = cash+stub+claim+marked
            assert abs(original_mark-net-(sales if 0<fraction<1 else ZERO)) < SMALL
            gain = net+paid-prev
            results.append(dict(year=y,month=m,day=day,paid=paid,cash=cash,claims=claim,
                                receivable=stub,net=net,gain=gain,fees=fees,sales=sales))
            prev = net
        assert not units
    assert len(results)==120 and abs(sum((x['gain']-x['paid'] for x in results),START)-prev)<SMALL
    return results

def compile_summary(ledger,policy):
    savings = ledger[59]['net']
    withdrawals = sum(r['paid'] for r in ledger)
    suffix = ledger[60:]
    misses = [x['day'] for x in suffix if not x['paid']] if policy!='keep' else []
    return dict(first_12=fmt(ledger[11]['net']),month_16=fmt(ledger[15]['net']),saving=fmt(savings),
                paid_bills=int(withdrawals//BILL),first_miss=misses[0] if misses else None,
                end=fmt(ledger[-1]['net']),cash=fmt(ledger[-1]['cash']),
                unpaid_dividends=fmt(ledger[-1]['claims']),sales_due=fmt(ledger[-1]['receivable']),
                restored=ledger[-1]['net']>=savings,
                trading_gain_2021_25=fmt(ledger[-1]['net']+withdrawals-savings),
                sale_tickets=sum(x['sales'] for x in ledger),fees=fmt(sum(x['fees'] for x in ledger)),
                **({'full':period(ledger),'first_year':period(ledger[:12]),
                    'subsequent_losses':sum(x['gain']<0 for x in ledger[12:]),
                    'subsequent_hits':sum(x['gain']>=BILL for x in ledger[12:])} if policy=='keep' else {}))

def conditional(compare):
    inputs = rows(FACTORS),rows(YIELDS),rows(ACTIONS)
    prices, dividends = extract(*inputs)
    test_guards(*inputs)
    model, summary = {}, {}
    for excluded,label,policy in product(('none','AMD'),RATES,('keep','annual','monthly')):
        ledger = history(prices,dividends,excluded,RATES[label],policy)
        key = (excluded,label,policy)
        summary['/'.join(key)] = compile_summary(ledger,policy)
        for x in ledger:
            model[key+(x['year'],x['month'])]=x
    assert len(model)==1440
    output('Reconstruction.json',summary)
    print('Primary:', {s:summary['none/standard/'+s] for s in ('keep','annual','monthly')})
    if compare:
        lead = RUN/'Months.csv'
        worst = {}
        for got in rows(lead):
            key = (got['omit'],got['cost'],got['policy'],int(got['year']),int(got['month']))
            expected = model.pop(key)
            for k,v in expected.items():
                if k=='day':
                    assert got[k]==v,(key,k,got[k],v)
                else:
                    delta=abs(D(got[k])-v)
                    worst[k] = max(worst.get(k,ZERO),delta)
                    assert delta<=(0 if k in ['paid','sales','year','month'] else CENT_TOL),(key,k,got[k],v)
        assert not model
        output('Match.json',{'sha256':fingerprint(lead),'matched_rows':1440,'checked_fields_per_row':14,
              'largest_absolute_difference':{k:str(v) for k,v in worst.items()},
              'dates_and_identities':'exact','negative_input_tests':7,'settlement_probes':3})
        print('Matched all 1440 month-end records.')

if __name__ == '__main__':
    which,what = sys.argv[1:]
    assert what in ('freeze','calculate','compare')
    receipt(which,what=='freeze')
    if what!='freeze':
        if which=='local':
            local()
        else:
            conditional(what=='compare')
