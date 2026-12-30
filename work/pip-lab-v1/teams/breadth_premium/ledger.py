"""PIP-249. Exact comparisons, matched opportunities and daily cash accounting."""
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from source import ONE, S, require

USD,CENT = 10**6,10**4
START = 40_000*USD
LIMIT = 4_000*USD
FIXED = 3_100*USD
PERIODS = {
    'early':(date(2024,2,1),date(2025,7,31)),
    'later':(date(2025,8,1),date(2026,11,30)),
}


def days(begin,end):
    for i in range((end-begin).days+1):
        yield begin+i*ONE


def signal(tapes,d,omit=''):
    valid = {}
    no_history,small = [],[]
    for n,t in sorted(tapes.items()):
        if n == omit:
            continue
        if not all(day in t.turnover for day in days(d-30*ONE,d-2*ONE)):
            no_history.append(n)
            continue
        if t.turnover[d-2*ONE] < 1_000_000*S*S:
            small.append(n)
            continue
        a = sorted(t.turnover[day] for day in days(d-29*ONE,d-2*ONE))
        valid[n] = (a[13]+a[14],Fraction(t.close[d-2*ONE],t.close[d-30*ONE]))
    by_volume = sorted(valid,key=lambda n:(-valid[n][0],n))
    six = by_volume[:6] if len(valid)>=6 else []
    count = min(3,sum(valid[n][1]>1 for n in six))
    pick = lambda pool: sorted(pool,key=lambda n:(-valid[n][1],n))[:count]
    narrow,wide = pick(six),pick(by_volume)
    require(len(narrow)==len(wide)==count and all(valid[n][1]>1 for n in narrow+wide),'slot matching')
    require(set(wide).intersection(six)<=set(narrow), 'nested substitution')
    return dict(eligible=by_volume,six=six,narrow=narrow,wide=wide,
                no_history=no_history,small=small)


def schedule(tapes,period,omit=''):
    a,b = PERIODS[period]
    return {d:signal(tapes,d,omit) for d in days(a,b-6*ONE) if d.weekday()==0}


def reason(tape,day,symbol,size):
    if size < (1 if symbol=='DOGE' else 5)*USD:
        return 'minimum'
    cap = tape.turnover.get(day-2*ONE)
    if cap is None:
        return 'unknown_volume'
    if size*100*S*S > cap*USD:
        return 'volume'
    return ''


def sell(principal,entry,exit_,rate):
    amount = principal*exit_//entry
    return amount,amount*(10_000-rate)//10_000


def best_sale(trades):
    a = min(trades,key=lambda r:(-r['net'],r['entry'],r['symbol']))
    return a['entry'],a['symbol']


def best_asset(trades):
    amounts = Counter()
    for r in trades:
        amounts[r['symbol']] += r['net']
    return min(amounts,key=lambda n:(-amounts[n],n))


def simulate(tapes,period,bps,mode,arm,plan,skip=None,omit=''):
    key = dict(period=period,bps=bps,mode=mode,arm=arm)
    begin,end = PERIODS[period]
    cash = start = 8*USD if mode=='pilot' else START
    paid = paid_month = closed = 0
    monthly_net = 0
    missing_marks = 0
    peak = cash
    peak_date = begin
    dd = Fraction(0)
    dd_start = dd_end = None
    dd_loss = 0
    exposed,days_open = 0,0
    weeks = Counter()
    holdings = {}
    trades,months,issues = [],[],[]
    failure = None
    denied = 0
    for d in days(begin,end):
        if d in plan:
            picks = (['BNB','BTC','ETH'] if d==min(plan) else []) if arm=='hold' else plan[d][arm]
            require(not holdings or arm=='hold', 'overlap')
            debit = FIXED if mode=='fixed' or arm=='hold' else (cash*775//10_000//CENT)*CENT
            principal = debit*10_000//(10_000+bps)
            for n in picks:
                if (str(d),n)==skip:
                    continue
                t = tapes[n]
                o = t.opening.get(d)
                reject = 'cash' if debit>cash else reason(t,d,n,principal)
                if not o:
                    reject = 'missing_open'
                if reject:
                    denied += 1
                    issues.append(dict(**key,day=str(d),symbol=n,action='buy',reason=reject))
                    continue
                require(n not in holdings and len(holdings)<3,'duplicate risk')
                cash -= debit
                exit_d = max(plan)+6*ONE if arm=='hold' else d+6*ONE
                holdings[n] = (d,o,debit,principal,exit_d)
                weeks[str(d)] += 1
        if holdings:
            exposed += sum(l[2] for l in holdings.values())
            days_open += 1
        for n in sorted(holdings):
            entry,o,debit,principal,sale_day = holdings[n]
            if sale_day != d:
                continue
            t = tapes[n]
            close = t.close.get(d)
            if close is None:
                reject = 'missing_close'
            else:
                gross,credit = sell(principal,o,close,bps)
                reject = reason(t,d,n,gross)
            if reject:
                failure = reject
                issues.append(dict(**key,day=str(d),symbol=n,action='sell',reason=reject))
                break
            del holdings[n]
            cash += credit
            monthly_net += credit-debit
            closed += credit-debit
            trades.append(dict(**key,entry=str(entry),exit=str(d),symbol=n,
                               debit=debit,principal=principal,gross=gross,credit=credit,net=credit-debit))
        if failure:
            break
        basis = sum(row[2] for row in holdings.values())
        require(cash>=0 and start+closed==paid+cash+basis,'funding identity')
        end_month = (d+ONE).month != d.month
        if end_month and mode=='payout':
            paid_month = max(0,min(LIMIT,cash,cash+basis-start))//CENT*CENT
            paid += paid_month
            cash -= paid_month
        if all(d in tapes[n].close for n in holdings):
            marked = cash+sum(sell(principal,o,tapes[n].close[d],bps)[1]
                              for n,(_,o,_,principal,_) in holdings.items())
            value = marked+paid
            if value>peak:
                peak,peak_date = value,d
            if Fraction(peak-value,peak)>dd:
                dd = Fraction(peak-value,peak)
                dd_loss = peak-value
                dd_start,dd_end = str(peak_date),str(d)
        else:
            marked = None
            missing_marks += 1
        if end_month:
            months.append(dict(**key,month=d.isoformat()[:7],net=monthly_net,cash=cash,basis=basis,
                               paid=paid_month,marked=marked))
            monthly_net = paid_month = 0
    if not failure:
        require(not holdings and cash+paid==start+sum(r['net'] for r in trades)
                and cash+paid==start+sum(r['net'] for r in months)
                and sum(r['paid'] for r in months)==paid,'end reconciliation')
    checkpoint = lambda k: months[k-1]['cash']+months[k-1]['basis'] if len(months)>=k else None
    complete = lambda v: None if failure else v
    complete_dd = lambda v: None if failure or missing_marks else v
    total_cost = sum(r['debit']-r['principal']+r['gross']-r['credit'] for r in trades)
    total_gross = sum(r['gross']-r['principal'] for r in trades)
    require(closed==total_gross-total_cost,'gross-cost reconciliation')
    summary = dict(**key,start=start,cash=complete(cash),net=complete(closed),paid=complete(paid),
                   costs=complete(total_cost),sales=len(trades),denied=denied,unpriced=int(bool(failure)),
                   dd_ppm=complete_dd(int(dd*1_000_000)),
                   worst=complete(min((r['net'] for r in months),default=None)),
                   hits=complete(sum(r['net']>=LIMIT for r in months)),
                   losing=complete(sum(r['net']<0 for r in months)),m12=checkpoint(12),m16=checkpoint(16),
                   gross=complete(total_gross),dd_loss=complete_dd(dd_loss),dd_start=complete_dd(dd_start),
                   dd_end=complete_dd(dd_end),entry_weeks=len(weeks),unique=len({r['symbol'] for r in trades}),
                   days_exposed=days_open,debit_days=exposed,missing_marks=missing_marks,block=failure,
                   open_at_stop=len(holdings),known_closed=closed,omit=omit or (' '.join(skip) if skip else ''),
                   min_ticket=min((r['debit'] for r in trades),default=None),
                   max_ticket=max((r['debit'] for r in trades),default=None))
    return summary,trades,months,issues


def comparison(period,bps,plan,accounts):
    narrow,wide = [accounts['fixed',a] for a in ('narrow','wide')]
    weekly = []
    mapping = []
    for summary,trades,*_ in (narrow,wide):
        rows = defaultdict(dict)
        for r in trades:
            rows[r['entry']][r['symbol']] = r['net']
        mapping.append(rows)
    for d,p in plan.items():
        left,right = (by_date[str(d)] for by_date in mapping)
        common = left.keys() & right.keys()
        require(all(left[n]==right[n] for n in common),'different return on shared lot')
        known = left.keys()==set(p['narrow']) and right.keys()==set(p['wide'])
        l,r = sum(left.values()),sum(right.values())
        weekly.append(dict(period=period,bps=bps,entry=str(d),count=len(p['wide']),matched=known,
                           shared=len(common),swapped=len(right)-len(common),
                           removed=' '.join(sorted(left.keys()-common)),added=' '.join(sorted(right.keys()-common)),
                           narrow=l if known else None,wide=r if known else None,delta=r-l if known else None))
    kin = [w for w in weekly if w['matched']]
    changed = [w for w in kin if w['swapped']]
    ok = len(kin)==len(weekly) and not narrow[0]['unpriced'] and not wide[0]['unpriced']
    delta = sum(w['delta'] for w in kin)
    if ok:
        require(delta==wide[0]['net']-narrow[0]['net'],'fixed pair attribution')
    best = max(changed,key=lambda w:w['delta'],default=None)
    return weekly,dict(period=period,bps=bps,weeks=len(weekly),matched=len(kin),changed=len(changed),
                       wins=sum(w['delta']>0 for w in changed),losses=sum(w['delta']<0 for w in changed),
                       swaps=sum(w['swapped'] for w in kin),shared=sum(w['shared'] for w in kin),
                       net_delta=delta if ok else None,best_week=best['entry'] if best else None,
                       best_delta=best['delta'] if best else None,
                       without_best=delta-best['delta'] if best and ok else None,
                       worst_delta=min((w['delta'] for w in changed),default=None),
                       matched_subtotal=delta)


def run(tapes):
    payload = {n:[] for n in ('Accounts','Trades','Monthly','Issues','Decisions','Pairs','Differences')}
    for period in PERIODS:
        plan = schedule(tapes,period)
        for d,obs in plan.items():
            payload['Decisions'].append(dict(period=period,entry=str(d),available=len(obs['eligible']),
                **{k:' '.join(v) for k,v in obs.items()}))
        for bps in (20,50):
            accounts = {}
            def collect(mode,arm,decisions=plan,**kw):
                records = simulate(tapes,period,bps,mode,arm,decisions,**kw)
                summary,trades,months,issues = records
                payload['Accounts'].append(summary)
                payload['Trades'].extend(trades)
                payload['Monthly'].extend(months)
                payload['Issues'].extend(issues)
                accounts[mode,arm] = records
            for arm in ('narrow','wide'):
                collect('fixed',arm)
                collect('compound',arm)
                collect('pilot',arm)
                s,r,*_ = accounts['compound',arm]
                if not s['unpriced'] and r:
                    collect('skip',arm,skip=best_sale(r))
            s,r,*_ = accounts['compound','wide']
            if not s['unpriced'] and r:
                omit = best_asset(r)
                reduced = schedule(tapes,period,omit)
                for arm in ('narrow','wide'):
                    collect('exclude',arm,reduced,omit=omit)
            collect('passive','hold')
            collect('payout','wide')
            weeks,delta = comparison(period,bps,plan,accounts)
            payload['Pairs'].extend(weeks)
            payload['Differences'].append(delta)
    return payload
