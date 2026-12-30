"""Rebuild each journal from the earlier price, supplied fills and actual settlement clock."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from journal import (
    D, defaultdict, Journal, EPS, ZERO, ONE, GOAL, BUDGET, FLOOR,
    HERE, LEAD, LAB, PINS, read_csv, hash_file, export, history, cents, near, require)
from collections import namedtuple
from itertools import product

OUT = LEAD/'results'
TAG = namedtuple('Tag', 'strategy cost policy scenario start')
ALL = ('drift', 'drift_no_best', 'first', 'qqq', 'cash')
COSTS = {'standard':D('0.0005'), 'stress':D('0.002')}
POLICIES = ('retain', 'lock_keep', 'soft', 'lock', 'float', 'eight')
SCENARIOS = ('normal','late','gap')
STARTS = ('2016-01','2021-01')
TINY = D('0.000001')


def expected_paths():
    return {TAG(*p) for p in product(ALL, COSTS, POLICIES, SCENARIOS, STARTS)
            if p[3]=='normal' or p[0] in ('drift','drift_no_best','qqq')
            and p[2] in ('soft','lock','float') and p[4]=='2016-01'}


def tag(row):
    return TAG(*(row[k] for k in TAG._fields))


def weights(rule, month, roster):
    if rule=='cash':
        return {}
    if rule=='qqq':
        return {'QQQ':ONE}
    group = 'no_best' if rule=='drift_no_best' else 'all'
    names = roster[group, '2016' if rule=='first' else month[:4]]
    require(len(names)==5, 'weight count')
    return dict.fromkeys(names, D('0.2'))


def sale_dollars(journal, prices, target, desired, initial_lock):
    """Price vector that was knowable at the previous close, before any shock."""
    values = {s:q*prices[s] for s,q in journal.units.items()}
    if initial_lock:
        return values
    remove = defaultdict(D)
    if target is not None:
        capital = max(ZERO, sum(values.values(),journal.free())-desired)
        for s,v in values.items():
            extra = v - capital*target.get(s,ZERO)
            if s not in target or extra>=25:
                remove[s] = extra
    need = desired - journal.free() - sum((v*(ONE-journal.rate)-ONE for v in remove.values()),ZERO)
    if need > TINY:
        left = {s:v-remove.get(s,ZERO) for s,v in values.items() if v-remove.get(s,ZERO)>TINY}
        available = sum(left.values(),ZERO)
        if available:
            fraction = (need+len(left.keys()-remove.keys())) / ((ONE-journal.rate)*available)
            for s,v in left.items():
                delta = max(ZERO if s in remove else D(25), fraction*v)
                remove[s] += min(v, delta)
    return {s:values[s] if values[s]-v<=TINY else v for s,v in remove.items()}


def buy_dollars(journal, prices, target, reserve):
    if target is None:
        return {}
    balance = max(ZERO, journal.free()+sum(journal.pending.values(),ZERO)-reserve)
    old = {s:q*prices[s] for s,q in journal.units.items()}
    total = sum(old.values(),balance)
    gross = {s:total*w-old.get(s,ZERO) for s,w in target.items()}
    desired = {s:v for s,v in gross.items() if v>=25}
    if not desired or balance<=len(desired):
        return {}
    factor = min(ONE,(balance-len(desired))/((ONE+journal.rate)*sum(desired.values())))
    return {s:v*factor for s,v in desired.items()}


def record_orders(j, rows, earlier, trade_day, settle_day, prices, prior, intended, side):
    require(earlier < trade_day <= settle_day, 'trade clock')
    require({r['ticker'] for r in rows} == intended.keys() and len(rows)==len(intended), 'order names')
    for row in rows:
        require((row['planned'],row['filled'],row['settled'],row['side'])==
                (earlier,trade_day,settle_day,side), 'journal chronology')
        ticker, quantity, gross, fee = row['ticker'], D(row['units']), D(row['gross']), D(row['fee'])
        require(ticker in prices and ticker in prior, 'missing order price')
        near(quantity*prices[ticker],gross,'adjusted close')
        realized, retired, closed = j.realized, j.retired, j.closed
        if side=='sell':
            near(quantity*prior[ticker],intended[ticker],'prior sale size')
            j.sell(ticker, quantity, gross, fee, trade_day, settle_day)
            basis = j.retired-retired
        else:
            near(gross,intended[ticker],'prior purchase size')
            j.buy(ticker,quantity,gross,fee)
            basis = gross+fee
        near(row['basis'],basis,'pooled basis')
        near(row['realized'],j.realized-realized,'trade profit')
        require(int(row['closed']) == j.closed-closed, 'trade closure')


def fmt(x):
    return format(x.quantize(D('0.01')), 'f')


def bill_check(amount, request, prepay, free, waiting_lock):
    expected = ZERO if waiting_lock else cents(min(request, free, max(ZERO, prepay-FLOOR)))
    require(amount == expected, ('payment discrepancy',str(amount),str(expected)))
    cash_cap = ZERO if waiting_lock else min(request,cents(free))
    parts = GOAL-request, request-cash_cap, cash_cap-amount
    require(min(parts)>=ZERO and sum(parts)+amount==GOAL,'bill components')
    return parts


def challenge():
    """Mutation examples must raise in the same routines used on real ledger rows."""
    j = Journal(COSTS['standard'])
    j.buy('x',D(100),D(38000),D(20))
    j.sell('x',D(100),D(100000),D(51),'2020-01-02','2020-01-07')
    probes = []
    def reject(name, action):
        try:
            action()
        except ValueError:
            probes.append(name)
        else:
            raise RuntimeError('undetected '+name)
    reject('advance spending from an unsettled sale',lambda: j.withdraw(GOAL))
    reject('advance purchase from an unsettled sale',lambda: j.buy('x',ONE,D(5000),D('3.5')))
    j.settle('2020-01-07')
    j.reserve(FLOOR)
    reject('reduce locked reserve',lambda: j.reserve(FLOOR-ONE))
    reject('invest protected dollars',lambda: j.buy('x',ONE,D(25000),D('13.5')))
    reject('omit fixed purchase charge',lambda: j.buy('x',ONE,D(1000),D('0.5')))
    reject('one cent less than funded amount',lambda: bill_check(GOAL-D('.01'),GOAL,FLOOR+GOAL,GOAL,False))
    reject('pay one cent below floor',lambda: bill_check(GOAL,GOAL,FLOOR+GOAL-D('.01'),GOAL,False))
    reject('pay before initial protection',lambda: bill_check(ONE,GOAL,FLOOR+GOAL,GOAL,True))
    reject('retroactive order',lambda: record_orders(j, [],'a','a','b',{},{},{},'sell'))
    j.buy('x',D(20),D(20000),D(11))
    reject('pay from protected cash',lambda: j.withdraw(GOAL))
    reject('carry missing price',lambda: j.exposure({}))
    reject('omit variable sale charge',lambda: j.sell('x',D(10),D(9000),ONE,'b','c'))
    ask = sale_dollars(j,{'x':D(1000)},None,GOAL,False)
    gross = ask['x']*D('0.9')
    j.sell('x',ask['x']/1000,gross,ONE+gross*j.rate,'b','c')
    j.settle('c')
    actual = cents(j.free())
    require(ZERO<actual<GOAL, 'unanticipated fall')
    components = bill_check(actual,GOAL,j.total({'x':D(900)}),j.free(),False)
    require(components == (ZERO,GOAL-actual,ZERO),'funding miss')
    j.withdraw(actual)
    j.reconcile({'x':D(900)})
    return dict(rejected=probes, price_fall_payment=fmt(actual), protected=fmt(j.locked))


def run_case(key, statements, orders, history_data):
    months, prices, schedule = history_data
    names = list(months)
    sequence = names[names.index(key.start):]
    require(sequence == [m['month'] for m in statements], 'month coverage')
    j = Journal(COSTS[key.cost])
    base = peak = BUDGET
    dd = ZERO
    crossed = locked = False
    multiplier = ONE
    prior = months[names[names.index(key.start)-1]][-1]
    last = prices[prior]
    start_marks = None
    start_realized = ZERO
    first_bill, activation = '', ZERO
    max_using_old = max_unrealized = ZERO
    draw_from_past_day = excess_eligible_day = ''
    count = full = losing = hits = zeros = 0
    payable = {}
    parts = [ZERO,ZERO,ZERO]
    ending25 = None
    day_count = 0
    for k, row in enumerate(statements):
        month = row['month']
        try:
            days = months[month]
            start = k==0
            reset = start or (month[5:]=='01' and key.strategy.startswith('drift'))
            eligible = k>=96 if key.policy=='eight' else crossed
            initial_lock = eligible and not locked and key.policy in ('lock_keep','lock','eight','float')
            active = eligible and key.policy not in ('lock_keep','retain')
            require(int(row['active'])==int(active),'active')
            if active and start_marks is None:
                start_marks = j.contributions(last)
                start_realized = j.realized
                first_bill, activation = days[3], base
                if key.scenario=='gap':
                    multiplier = D('0.9')
            near(row['opening'],base,'opening assets')
            request = min(GOAL,cents(base-FLOOR)) if active else ZERO
            require(request == D(row['request']), 'request')
            desired = min(GOAL*2,cents(base-FLOOR)) if key.policy=='float' and active else request
            if reset:
                target = weights(key.strategy,month,schedule)
            elif initial_lock:
                values = {s:q*last[s] for s,q in j.units.items()}
                target = {s:v/sum(values.values()) for s,v in values.items()}
            else:
                target = None
            intended = sale_dollars(j,last,target,desired,initial_lock)
            late = active and key.scenario=='late'
            buy_idx = (4 if late else 3) if intended else 0
            buy_day = days[buy_idx]
            trades = orders.pop(month,[])
            sales = [r for r in trades if r['side']=='sell']
            buys = [r for r in trades if r['side']=='buy']
            require(len(sales)+len(buys)==len(trades),'trades')
            original_cash = j.free()
            prior_sale_cash = sum((v*(ONE-j.rate)-ONE for v in intended.values()),ZERO)
            begin_proceeds, begin_realized, begin_fees, begin_closed = j.proceeds,j.realized,j.fees,j.closed
            paid = ZERO
            for i,day in enumerate(days):
                day_count += 1
                p = prices[day] if multiplier==ONE else {s:q*multiplier for s,q in prices[day].items()}
                if i==0 and intended:
                    record_orders(j, sales,prior,day,buy_day,p,last,intended,'sell')
                if i==buy_idx:
                    j.settle(day)
                    if initial_lock:
                        require(not j.units,'initial liquidation')
                        j.reserve(min(j.cash,FLOOR))
                        locked = True
                    demand = buy_dollars(j,last,target,max(ZERO,desired-paid))
                    record_orders(j,buys,prior,day,day,p,last,demand,'buy')
                if i==3 and active:
                    before = j.total(p)
                    settled_realized = begin_realized if j.pending else j.realized
                    require(row['bill_date']==day,'due day')
                    near(row['prepay_net'],before,'net before payment')
                    near(row['prepay_cash'],j.free(),'available cash before payment')
                    near(row['payment_day_realized'],settled_realized,'realized at settlement')
                    paid = D(row['paid'])
                    partial = bill_check(paid,request,before,j.free(),initial_lock and not locked)
                    for a,v in enumerate(partial):
                        parts[a] += v
                    j.withdraw(paid)
                    count += 1
                    full += int(paid==GOAL)
                    zeros += int(paid==ZERO)
                    unpaid = GOAL-paid
                    lag = j.proceeds - begin_proceeds - prior_sale_cash
                    payable[day] = dict(date=day,paid=fmt(paid),unmet=fmt(unpaid),
                           request_cap=fmt(partial[0]),cash_short=fmt(partial[1]),payment_cap=fmt(partial[2]),
                           opening_free=fmt(original_cash),expected_net_sale=fmt(prior_sale_cash),
                           sale_change=fmt(lag),pending=fmt(sum(j.pending.values(),ZERO)),
                           protected=fmt(j.locked),realized_by_payment=fmt(settled_realized))
                    if j.paid - max(ZERO,settled_realized) > max_unrealized:
                        max_unrealized = j.paid - max(ZERO,settled_realized)
                        excess_eligible_day = day
                net = j.total(p)
                peak = max(peak,net)
                dd = max(dd,ONE-net/peak)
                prior, last = day,p
            require(int(row['sales'])==len(intended)==len(sales) and int(row['buys'])==len(buys),'monthly orders')
            require(int(row['closures'])==j.closed-begin_closed,'closed positions')
            require(D(row['paid'])==paid,'payment outside schedule')
            near(row['fees'],j.fees-begin_fees,'charged monthly fees')
            near(row['closing'],net,'net value at month end')
            near(row['realized'],j.realized,'cumulative profit')
            near(row['open_gain'],j.reconcile(last),'open gain')
            near(row['free'],j.free(),'unprotected cash')
            near(row['protected'],j.locked,'protected cash')
            near(row['exit_fee'],sum((ONE+q*last[s]*j.rate for s,q in j.units.items()),ZERO),'one exit fee')
            near(row['gain'],net-base+paid,'monthly gain')
            require(abs(D(row['drawdown'])-dd)<D('1E-8'),'peak drawdown')
            require(net>=0,'insolvent')
            if active:
                losing += int(net-base+paid<0)
                hits += int(net-base+paid>=GOAL)
                if activation-net>max_using_old:
                    max_using_old = activation-net
                    draw_from_past_day = day
            if month=='2025-12':
                ending25 = dict(net=fmt(net),paid=fmt(j.paid),active=count,full=full,
                       active_gain=fmt(net+j.paid-activation) if count else '',
                       marks=j.contributions(last),unmet=fmt(count*GOAL-j.paid))
            if net>=160000:
                crossed = True
            base = net
        except Exception as error:
            raise RuntimeError(key,month,str(error)) from error

    require(not orders,'order dates outside horizon')
    marks = j.contributions(last)
    active_marks = {s:v-(start_marks or {}).get(s,ZERO) for s,v in marks.items()} if count else {}
    active_gain = sum(active_marks.values(),ZERO)
    if count:
        near(active_gain,net+j.paid-activation,'active net')
    require(sum(parts) == count*GOAL-j.paid,'missing dollars')
    winners = []
    for s in sorted(marks):
        winners.append(dict(**key._asdict(),ticker=s,all_gain=fmt(marks[s]),
                active_gain=fmt(active_marks[s]) if count else '',
                through_2025=fmt(ending25['marks'].get(s,ZERO)),
                active_through_2025=fmt(ending25['marks'].get(s,ZERO)-start_marks.get(s,ZERO))
                if ending25['active'] else ''))
    largest = max(marks,key=marks.get,default='')
    biggest = max(active_marks,key=active_marks.get,default='')
    failures = [b for b in payable.values() if D(b['unmet'])]
    worst = max(failures,key=lambda b:D(b['unmet']),default={})
    small = [b for b in failures if D(b['unmet'])<=10]
    summary = dict(**key._asdict(), months=len(sequence), sessions=day_count, buys=j.buys,sales=j.sales,
                   closed=j.closed,fees=fmt(j.fees),sales_net=fmt(j.proceeds),returned_basis=fmt(j.retired),
                   realized=fmt(j.realized),open_gain=fmt(j.reconcile(last)),paid=fmt(j.paid),net=fmt(net),
                   free=fmt(j.free()),locked=fmt(j.locked),first_bill=first_bill,active=count,full=full,
                   partial=count-full-zeros,zeros=zeros,goal_gains=hits,losses=losing,
                   active_gain=fmt(active_gain),active_realized=fmt(j.realized-start_realized) if count else '',
                   active_start=fmt(activation) if count else '',max_prior_gain_draw=fmt(max_using_old),
                   prior_gain_draw_day=draw_from_past_day,peak_paid_over_realized=fmt(max_unrealized),
                   peak_paid_over_realized_day=excess_eligible_day,unmet=fmt(sum(parts)),
                   request_cap=fmt(parts[0]),cash_short=fmt(parts[1]),payment_cap=fmt(parts[2]),
                   first_miss=failures[0]['date'] if failures else '',worst_miss=worst.get('date',''),
                   worst_gap=worst.get('unmet',''),misses_to_10=len(small),
                   missing_to_10=fmt(sum((D(b['unmet']) for b in small),ZERO)),
                   biggest=largest,biggest_gain=fmt(marks.get(largest,ZERO)),
                   active_biggest=biggest,active_biggest_gain=fmt(active_marks.get(biggest,ZERO)),
                   active_other_gain=fmt(active_gain-active_marks.get(biggest,ZERO)),
                   **{'dec2025_'+name:v for name,v in ending25.items() if name!='marks'})
    return summary, [dict(**key._asdict(),**v) for v in payable.values()], winners


def inputs():
    fixed = [*PINS,HERE/'journal.py',HERE/'check.py',LEAD/'Plan.md',LEAD/'Freeze.json']
    require(hash_file(LEAD/'Plan.md')=='55e50b1f7d8e5b09ee54034616db33fd63a4e8bd2db5738d31d4546e14ad0446',
            'changed protocol')
    return {f.relative_to(LAB).as_posix():hash_file(f) for f in fixed}


def run():
    import json
    require(json.loads((HERE/'Seal.json').read_bytes())==inputs(),'checker seal')
    artifacts = [OUT/'Orders.csv',OUT/'Months.csv']
    before = {f.name:hash_file(f) for f in artifacts}
    probes = challenge()
    data = history()
    statements = defaultdict(list)
    events = defaultdict(lambda:defaultdict(list))
    for m in read_csv(artifacts[1]):
        statements[tag(m)].append(m)
    for o in read_csv(artifacts[0]):
        events[tag(o)][o['filled'][:7]].append(o)
    require(len(statements)==156 and statements.keys()==expected_paths(),'path set')
    require(set(events)<set(statements),'path names')
    require(sum(len(v) for v in statements.values())==16056,'month count')
    n_orders = sum(len(items) for case in events.values() for items in case.values())
    audits, bills, company = [],[],[]
    for key in sorted(statements):
        audit, rows, gains = run_case(key,statements[key],events[key],data)
        audits.append(audit)
        bills.extend(rows)
        company.extend(gains)
    require(sum(a['buys']+a['sales'] for a in audits)==n_orders,'journal count')
    require(before == {f.name:hash_file(f) for f in artifacts},'changed inputs')
    require(json.loads((HERE/'Seal.json').read_bytes())==inputs(),'checker changed')
    files = {k:export(k,v) for k,v in [('Audit.csv',audits),('Bills.csv',bills),('Contributions.csv',company)]}
    info = dict(seal=hash_file(HERE/'Seal.json'),inputs=before,outputs=files,
                cases=len(audits),session_checks=sum(a['sessions'] for a in audits),
                monthly_checks=sum(a['months'] for a in audits),order_checks=n_orders,eligible_bills=len(bills),
                synthetic=probes,contributions=len(company))
    print(info)
    print(export('Receipt.json',info))


if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
            sys.dont_write_bytecode, 'Python 3.12 -B -I -S')
    if sys.argv[1:] == ['seal']:
        print(export('Seal.json',inputs()))
    elif sys.argv[1:] == ['verify']:
        run()
    else:
        raise SystemExit('seal or verify')
