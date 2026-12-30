"""PIP-233. Closed monthly windows and end-of-session economic comparisons."""
from calendar import monthrange
from datetime import date
from decimal import Decimal as D, localcontext
from source import PRECISION, SECTORS, check, fmt, metadata
from scanner import signal
from calendar_check.sessions import sessions

START = D('40000')
GOAL = D('4000')
COSTS = {'low': (D('0.35'), D('.0001')), 'standard': (D(1), D('.0005')), 'stress': (D(1),D('.002'))}
STRATEGIES = ('passive','trend','cash','breadth')

class Unfunded(ValueError):
    """Keep a failed path unavailable, never replenish it from a different account."""

def month_last(d):
    lo = d.replace(day=1)
    hi = d.replace(day=monthrange(d.year,d.month)[1])
    return sessions(lo, hi)[-1]

def intervals(a):
    dates, ps = a.dates, a.prices
    indices = [i for i in range(1,len(dates)) if
               ((i+1 < len(dates) and dates[i+1].month != dates[i].month)
                 or (i+1 == len(dates) and dates[i] == month_last(dates[i])))]
    intervals, warm = [], 0
    for i,j in zip(indices,indices[1:]):
        check(j > i and dates[i] == month_last(dates[i]) and dates[j] == month_last(dates[j]),
              'A month ended before its final scheduled close')
        if i < 253:
            warm += 1
            continue
        q = signal(ps,i-1)
        intervals.append({
            'signal_date':dates[i-1].isoformat(),'start':dates[i].isoformat(),
            'end':dates[j].isoformat(),'period':dates[j].isoformat()[:7],
            'open':ps['SPY'][i],'close':ps['SPY'][j],
            'passive':True,'cash':False,'trend':q['trend_only'],
            'breadth':None if q['status']=='withheld' else q['status']=='matched',
            'sectors_above_200':q['sectors_above_200'],'sectors_evaluated':q['sectors_evaluated']
        })
    pending = None
    if indices and indices[-1] < len(dates)-1 and indices[-1] >= 253:
        i = indices[-1]
        pending = {'through':a.as_of,'start':dates[i].isoformat(),
                   'signal_date':dates[i-1].isoformat(),'status':'incomplete_month',
                   'market':signal(ps,i-1),'scored':False,'economic_gain':None}
    return intervals, warm, pending

def ledger(pairs, active, strategy, cost):
    check(len(active)==len(pairs) and all(type(t) is bool for t in active), 'Missing decision')
    fixed, rate = COSTS[cost]
    prev = cash = START
    basis = units = D(0)
    months = []
    for n,(p,on) in enumerate(zip(pairs,active)):
        close,opening = p['close'],p['open']
        if n:
            check(pairs[n-1]['end']==p['start'] and pairs[n-1]['close']==opening,
                  'Nonconsecutive intervals')
        bought = bool(on and not units)
        sold = bool(on and (n+1==len(active) or not active[n+1]))
        fees = realized = D(0)
        if bought:
            if cash <= fixed:
                raise Unfunded('Insufficient funds at entry to ' + p['period'])
            basis = cash
            principal = (basis-fixed)/(1+rate)
            fees = fixed + principal*rate
            units = principal/opening
            cash = D(0)
        check(bool(units) == on,'Exposure mismatch')
        exit_fee = fixed + units*close*rate if on else D(0)
        proceeds = units*close-exit_fee if on else D(0)
        if on and proceeds <= 0:
            raise Unfunded('Insufficient funds for liquidation in ' + p['period'])
        if sold:
            cash,units = proceeds,D(0)
            realized = cash-basis
            fees += exit_fee
            basis = D(0)
        value = proceeds if on else cash
        months.append({k:p[k] for k in ('period','signal_date','start','end','close')} | {
            'strategy':strategy,'cost':cost,'active':on,'units':units,'cash':cash,'basis':basis,
            'net':value-prev,'value':value,'fees':fees,'bought':bought,'sold':sold,'realized':realized})
        prev = value
    if months:
        check(not units and abs(cash - START - sum(x['realized'] for x in months)) < D('1e-16'),
              'Unsettled final balance')
    return months

def economics(m,opening):
    count = len(m)
    check(count>0,'No observations')
    start,end = m[0]['period'],m[-1]['period']
    result = m[-1]
    gain = result['value']-opening
    check(abs(gain-sum(x['net'] for x in m)) < D('1e-16'),'Ledger imbalance')
    hi=opening
    trough=dd=D(0)
    for v in m:
        hi=max(hi,v['value'])
        trough=max(trough,hi-v['value'])
        dd=min(dd,100*(v['value']/hi -1))
    best=max(m,key=lambda v:v['net'])
    worst=min(m,key=lambda v:v['net'])
    return {
        'from':start,'through':end,'months':count,'opening_value':opening,'ending_value':result['value'],
        'ending_cash':result['cash'],'open_cost':result['basis'],'open_units':result['units'],
        'net':gain,'closed_net':sum((x['realized'] for x in m),D(0)),'monthly_average':gain/count,
        'target_gain':GOAL*count,'target_met':gain >= GOAL*count,
        'positive_months':sum(v['net'] > 0 for v in m),
        'losing_months':sum(v['net'] < 0 for v in m),
        'months_at_goal':sum(v['net'] >= GOAL for v in m),
        'months_in_spy':sum(v['active'] for v in m),
        'purchases':sum(v['bought'] for v in m),'sales':sum(v['sold'] for v in m),
        'fees':sum((v['fees'] for v in m),D(0)),
        'peak_to_trough_usd':trough,'drawdown_pct':dd,
        'best_month':best['period'],'best_net':best['net'],
        'worst_month':worst['period'],'worst_net':worst['net']
    }

def windows(months):
    out = {'all':economics(months,START), 'first_year':None,'following':None,'last_year':None}
    rolling = []
    if len(months)>=12:
        out['first_year'] = economics(months[:12],START)
        for n in range(12,len(months)+1):
            prior = START if n==12 else months[n-13]['value']
            p = economics(months[n-12:n],prior)
            rolling.append({k:p[k] for k in ('from','through','net','target_met')})
        out['last_year'] = economics(months[-12:],START if len(months)==12 else months[-13]['value'])
    if len(months)>12:
        out['following'] = economics(months[12:],months[11]['value'])
    out['rolling_years'] = len(rolling)
    out['rolling_years_at_goal'] = sum(r['target_met'] for r in rolling)
    out['each_year'] = rolling
    return out

def assess(summaries):
    reasons=[]
    for cost in ('standard','stress'):
        paths = summaries[cost]
        if any(k not in paths for k in STRATEGIES):
            reasons.append(f'{cost} breadth or comparison unavailable')
            continue
        for window in ('first_year','following'):
            val = paths['breadth'][window]
            if not val:
                reasons.append(f'{cost} {window} incomplete')
                continue
            for k in ('cash','passive','trend'):
                if val['net'] <= paths[k][window]['net']:
                    reasons.append(f'{cost} {window} failed to beat {k}')
            if not val['target_met']:
                reasons.append(f'{cost} {window} fell short of the monthly average goal')
        if paths['breadth']['all']['sales'] < 100:
            reasons.append(f'{cost} fewer than 100 completed sales')
        if 'omit_best' not in paths or not paths['omit_best']['all']['target_met']:
            reasons.append(f'{cost} no evidence after omitting the strongest positive month')
    return {'simulation_check':'failed' if reasons else 'further_simulation_only','reasons':reasons}

def strings(data):
    if type(data) is D:
        return fmt(data)
    if isinstance(data,dict):
        return {k:strings(v) for k,v in data.items()}
    if isinstance(data,(list,tuple)):
        return [strings(v) for v in data]
    return data

def score(a):
    with localcontext() as ctx:
        ctx.prec = PRECISION
        pairs,ignored,pending = intervals(a)
        missing = [k for k in SECTORS if k not in a.prices]
        rows=[]
        summaries={}
        failures=[]
        for name in COSTS:
            by = summaries[name] = {}
            if not pairs:
                continue
            for strategy in STRATEGIES:
                if strategy=='breadth' and missing:
                    continue
                active = [p[strategy] for p in pairs]
                try:
                    m = ledger(pairs,active,strategy,name)
                except Unfunded as err:
                    failures.append({'cost':name,'strategy':strategy,'reason':str(err)})
                    continue
                rows.extend(m)
                by[strategy]=windows(m)
                if strategy=='breadth':
                    i=max(range(len(m)),key=lambda x:m[x]['net'])
                    if m[i]['net'] > 0:
                        replay=active.copy()
                        replay[i]=False
                        try:
                            reduced=ledger(pairs,replay,'omit_best',name)
                        except Unfunded as err:
                            failures.append({'cost':name,'strategy':'omit_best','reason':str(err)})
                            continue
                        rows.extend(reduced)
                        by['omit_best']=windows(reduced) | {'omitted':m[i]['period']}
        return strings({
            **metadata(a),'kind':'test','first_capital':START,'monthly_goal':GOAL,
            'costs':{k:{'fixed_usd':f,'rate_per_leg':r} for k,(f,r) in COSTS.items()},
            'coverage':{'full_months':len(pairs),'warmup_intervals_skipped':ignored,'incomplete':pending,
                        'withheld_paths':failures,
                        'missing_sectors':missing,'breadth_available':not missing and bool(pairs)},
            'assumptions':[
                'Signals precede the monthly entry close by one full session.',
                'Each independent account starts with $40,000. No borrowing, interest or withdrawals.',
                'Costs per fill are hypothetical. Fractional adjusted-price units cannot establish accepted orders.',
                'Value is the net estimate after a potential sale. Cash excludes holdings. Realized is booked on actual simulated exits.',
                'FX, personal tax, fees outside the model and intramonth declines remain unmeasured.',
                'Known survivors, changing sector membership, revised histories and overlapping rolling years limit inference.'
            ],
            'assessment':assess(summaries),'summaries':summaries,'decisions':pairs,'months':rows
        })
