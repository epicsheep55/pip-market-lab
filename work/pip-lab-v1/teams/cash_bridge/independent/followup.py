"""Independent extension for alternative settlement dates and separate post-saving pay."""
from collections import defaultdict
from datetime import datetime,timezone
from functools import lru_cache
from itertools import product
import json
import sys
from arithmetic import BILL,CALENDAR,METHODS,NAMES,SESSIONS,SHOCKS,TARGETS,absences,replay,total,trade
from basket import BRIDGE,HOME,Basket,D,RATES,Z,cents,digest,equal,table
from compare import dates_of,readkey
from rebuild import save,seal,write

ORIGINAL = {readkey(r):r for r in table(HOME/'Rebuilt.csv')}
VARIANTS = ('month_end','opening','exit_only','expected','full')
OMITS = ('none','best','spending','saving')
BASE = HOME/'FollowupSeal.json'


def freeze(create=False):
    seal()
    plans = [BRIDGE/n/'Plan.md' for n in ('advance','takehome')]
    assert digest(plans[0])=='56a8a24e9536ddd7163399b40a6026de3415c381c3f2ec2a6118e9a7d4ea21f9'
    assert digest(plans[1])=='e0018b1e0c38371e8139f53ed30a7172b2cf98ced5ca766eb6f4f506c21d1cc9'
    files = plans + [HOME/n for n in ('Seal.json','Followup.md','followup.py','compare.py','Rebuilt.csv')]
    observed = {p.relative_to(BRIDGE).as_posix():digest(p) for p in files}
    if create:
        assert not BASE.exists()
        save(BASE.name,dict(utc=datetime.now(timezone.utc).isoformat(),inputs=observed))
    else:
        assert json.loads(BASE.read_text())['inputs']==observed


@lru_cache(maxsize=512)
def funding(start,strategy,cost,saved,omit):
    base = (start,strategy,cost,saved,'bridge','steady',omit)
    swap = dates_of(ORIGINAL[base])
    rows = replay(base,swap)
    m59,m60 = rows[58],rows[59]
    equal(m59['closing'],m59['portfolio_cash'])
    ym = m60['month']
    method = 'cash' if ym in swap else strategy
    record = trade(ym,method,cost,m59['closing'],(),bool(m59['delay']),'hold',Z,Z)
    equal(record.net+saved,m60['closing'])
    assert not m60['pending'] and not record.wait
    state = record.cash + saved,record.holdings,False
    return m60['assets'],m60['carry'],m60['closing'],state,swap


@lru_cache(maxsize=25000)
def investment(ym,method,cost,state,early):
    """No bill or salary input may affect the positions sold at this close."""
    cash,held,delayed = state
    book = Basket(cash,RATES[cost],dict(held))
    days,desired = CALENDAR[ym],TARGETS[method,ym]
    sold = book.trim(days[0][1],desired)
    purchase = 3 if sold or delayed else 0
    exit_index = len(days) - (5 if early else 1)
    assert 0 <= purchase < exit_index
    visible = Z
    for i in range(exit_index+1):
        prices = days[i][1]
        if i==purchase:
            book.add(prices,desired)
        visible += sum(book.quotes(prices).values(),Z)
    sale = book.sell_all(days[exit_index][1])
    assert not book.units
    assert days[exit_index][0]<days[-1][0] if early else days[exit_index][0]==days[-1][0]
    return book.cash,book.trades,sale,visible/len(days),days[exit_index][0]


def run(start,strategy,cost,saved,pay,shock,omit,rule):
    switched,carry,opening,state,swap = funding(start,strategy,cost,saved,omit)
    principal = D(40000+saved*60)
    times = SESSIONS[SESSIONS.index(start)+60:]
    missed = absences(shock,len(times)+60)
    pending = paid = received = gained = Z
    h = []
    open_bill = rule!='month_end'
    fast = rule in ('expected','full')
    early = fast or rule=='exit_only'
    for n,ym in enumerate(times,61):
        days = CALENDAR[ym]
        prior = pending
        begin = carry
        income = D(pay) if n not in missed else Z
        if open_bill:
            used = min(BILL,begin)
            carry = begin-used+prior
        else:
            used = min(BILL,begin+prior+income)
            carry = begin+prior+income-used
        if prior>0:
            assert n>61 and h[-1]['sale_clock'] < days[3][0]
        fund = 'cash' if ym in swap else strategy
        net,tickets,sold,exposed,clock = investment(ym,fund,cost,state,early)
        if open_bill and not fast:
            carry += income
        goal = BILL - pay if rule=='expected' else BILL
        allocation = min(max(Z,goal - carry),max(Z,cents(net-principal)))
        pending = Z if fast else allocation
        current = allocation if fast else Z
        if fast:
            assert days[-5][0]==clock
            carry += current + income
        gain = net - opening
        balance = net-allocation
        if allocation:
            assert balance>=principal
        if strategy=='cash':
            assert allocation == gain == tickets.charges == 0
        paid += used
        received += income
        gained += gain
        state = balance,(),sold
        assets = balance + carry + pending
        equal(assets + paid,switched + received + gained)
        equal(carry + used,begin+income+prior+current)
        h.append(dict(n=n,month=ym,deadline=days[0 if open_bill else -1][0],sale_clock=clock,
                      release_prior=prior,previous_day=days[3][0] if prior else '',
                      release_current=current,current_day=days[-1][0] if current else '',
                      carry_open=begin,income=income,paid=used,gap=BILL-used,carry=carry,
                      allocated=allocation,pending=pending,opening=opening,gain=gain,fees=tickets.charges,
                      buys=tickets.buys,sales=tickets.sells,exposure=exposed,sessions=len(days),
                      closing=balance,assets=assets))
        opening = balance
    result = dict(bills=len(h),full=sum(r['paid']==BILL for r in h),gap=total(h,'gap'),
                  first_miss=next((r['month'] for r in h if r['gap']),''),
                  first_paid=h[0]['paid'],second_paid=h[1]['paid'],paid=paid,income=received,
                  opening_reserve=h[0]['carry_open'],switch_wealth=switched,gain=gained,
                  fees=total(h,'fees'),exposure=sum(r['sessions']*r['exposure'] for r in h)/total(h,'sessions'),
                  closing=balance,principal=principal,principal_short=max(Z,principal-balance),
                  carry=carry,peak_carry=max(r['carry'] for r in h),pending=pending,
                  assets=assets,wealth_change=assets-switched,worst_gain=min(r['gain'] for r in h),
                  losses=sum(r['gain']<0 for r in h))
    if saved==pay and rule=='month_end':
        ref = ORIGINAL[(start,strategy,cost,saved,'bridge',shock,omit)]
        for field,name in [('closing','final_cash'),('gain','spending_phase_gain'),('gap','gap'),
                           ('fees','phase_fees'),('assets','final_assets'),('paid','paid'),('full','full_bills')]:
            assert abs(result[field]-D(ref[name]))<D('1e-10')
    return result,h


def advances():
    for year,strategy,cost,saved in product((2017,2021),METHODS,RATES,(1000,2000)):
        for omit in OMITS if year==2017 else OMITS[:1]:
            for rule in VARIANTS:
                for shock in SHOCKS if omit=='none' else SHOCKS[:1]:
                    start = f'{year}-01'
                    key = (start,strategy,cost,saved,shock,omit,rule)
                    a,h = run(start,strategy,cost,saved,saved,shock,omit,rule)
                    if shock=='steady':
                        steady = h[0]
                    if rule in ('expected','full'):
                        assert steady['allocated']==h[0]['allocated']
                    yield key,a,h


def later_pay():
    for strategy,cost,saved in product(METHODS,RATES,(1000,2000)):
        for omit in OMITS:
            for shock in ('steady','consecutive') if omit=='none' else ('steady',):
                for pay in range(0,2001,100):
                    key = (strategy,cost,saved,pay,shock,omit)
                    a,h = run('2017-01',strategy,cost,saved,pay,shock,omit,'month_end')
                    if pay==0:
                        baseline = h[0]
                    assert baseline['gain']==h[0]['gain'] and baseline['fees']==h[0]['fees']
                    yield key,a,h


def good(a):
    return a['gap']==0 and a['principal_short']==0 and a['wealth_change']>=0 and a['carry']+a['pending']>=BILL


def breakdown():
    out = []
    for key,a in ORIGINAL.items():
        short = D(a['opening_wealth_used'])
        bills = D(a['paid'])-D(a['income'])
        gain = D(a['spending_phase_gain'])
        used = max(Z,bills-max(Z,gain))
        loss = max(Z,-gain)
        assert bills>=0 and abs(short-used-loss)<D('1e-10')
        if short-used>D('.00001'):
            out.append(dict(zip(NAMES,key))|dict(asset_decline=short,bills_from_prior_wealth=used,
                                                 net_investment_loss=loss))
    write('Wealth.csv',out)
    return len(out)


def calculate():
    freeze()
    a_keys = ('start','strategy','cost','contribution','shock','omit','rule')
    t_keys = ('strategy','cost','contribution','pay','shock','omit')
    controls = breakdown()
    advance,paygrid = [],[]
    a_months=t_months=0
    for key,a,h in advances():
        advance.append(dict(zip(a_keys,key))|a)
        a_months+=len(h)
    across = defaultdict(lambda:defaultdict(list))
    for key,a,h in later_pay():
        paygrid.append(dict(zip(t_keys,key))|a)
        t_months+=len(h)
        strategy,cost,saved,pay,shock,omit = key
        across[strategy,saved][pay].append(a)
    assert (len(advance),a_months,len(paygrid),t_months)==(1320,48240,2520,136080)
    thresholds = []
    for (method,saved),payments in across.items():
        assert all(len(gs)==10 for gs in payments.values())
        passing = [p for p,gs in payments.items() if all(a['gap']==0 for a in gs)]
        intact = [p for p,gs in payments.items() if all(good(a) for a in gs)]
        thresholds.append(dict(strategy=method,contribution=saved,bills=min(passing,default=''),
                               bills_and_assets=min(intact,default=''),grid_passing=len(passing),
                               grid_passing_all_conditions=len(intact)))
    write('Advanced.csv',advance)
    write('LaterPay.csv',paygrid)
    write('Thresholds.csv',thresholds)
    print('advance',len(advance),a_months,'takehome',len(paygrid),t_months,'negative periods',controls)


if __name__=='__main__':
    if sys.argv[1:]==['seal']:
        freeze(True)
    elif not sys.argv[1:]:
        calculate()
    else:
        raise SystemExit('Seal once or run without arguments.')
