"""Independent evaluator and exposure audit. No price or report access on import."""
from reconstruct import A, B, C, CAPITAL, ORIGIN, RATES, grade, ensure, at
from datetime import datetime,UTC

PERIODS = {'full':(A,C),'early':(A,B),'late':(B,C)}
def month(i):
    return datetime.fromtimestamp(at(i),UTC).strftime('%Y-%m')

def coverage(series, scores, a,b):
    dec = len(range(a,b,6))
    names = {}
    for sym,(opening,_,_) in series.items():
        usable = b-a-opening[a:b].count(0.)
        complete = sum(sym in scores[i] for i in range(a,b,6))
        names[sym] = dict(usable=usable,complete=complete)
    grid = [grade(scores[i],'') for i in range(a,b,6)]
    usable = sum(x['usable'] for x in names.values())
    complete = sum(x['complete'] for x in names.values())
    quorum = sum(n>=4 for n,_ in grid)
    signals = sum(bool(winner) for _,winner in grid)
    k = len(series)
    return dict(hours=b-a,decisions=dec,quorum=quorum,signals=signals,usable=usable,complete=complete,
                adequate=quorum*20>=19*dec and usable*5>=4*k*(b-a) and complete*5>=4*k*dec,names=names)

def marks(series, sales, summary, rate):
    """One event per observed opening mark and one per completed sale value."""
    def path(symbol,entry,stake,cash,last,action):
        first_i, last_i = (entry-ORIGIN)//3600, (last-ORIGIN)//3600
        opens = series[symbol][0]
        for i in range(first_i,last_i+int(action!='gap')):
            ensure(opens[i]>0,'gap inside priced history')
            raw = int(stake*(opens[i]/opens[first_i]))
            yield at(i),symbol,'open',raw,cash
        if action!='gap':
            ratio = opens[last_i]/opens[first_i]
            if action=='stop':
                ratio = min(.85,ratio)
            yield last,symbol,'sale',int(stake*ratio),cash
    before = CAPITAL
    for t in sales:
        cash = before-t['paid']
        yield from path(t['symbol'],t['entry'],t['stake'],cash,t['exit'],t['reason'])
        ensure(t['cash']==cash+t['received'],'settlement drift')
        before = t['cash']
    if summary['unpriced_at']:
        cash = before-summary['open_stake']-RATES[rate][1]
        ensure(cash==summary['cash'],'open cash drift')
        yield from path(summary['open_symbol'],summary['open_entry'],summary['open_stake'],
                        cash,summary['unpriced_at'],'gap')

def stats(series,sales,r,rate):
    best = None
    over = n = opens = high_opens = high_sales = 0
    for t,s,mode,raw,cash in marks(series,sales,r,rate):
        n += 1
        high = 9*raw>cash
        over += high
        opens += mode=='open'
        high_opens += bool(high and mode=='open')
        high_sales += bool(high and mode=='sale')
        if best is None or raw*best[1]>cash*best[0]:
            best = (raw,cash,t,s,mode)
    if best:
        raw,cash,t,s,mode = best
        fraction = raw/(raw+cash)
    else:
        raw,cash,t,s,mode,fraction = None,None,None,'','',None
    return dict(marks=n,over=over,open_marks=opens,high_opens=high_opens,high_sales=high_sales,
                top_raw=raw,top_cash=cash,top_t=t,top_symbol=s,top_kind=mode,top_fraction=fraction)

def compare(paths, holds, coverage_info, window):
    ordinary = paths['renew','standard','']
    fixed = paths['fixed','standard','']
    ex = [p['net'] for (mode,k,d),p in paths.items() if mode=='renew' and k=='standard' and d]
    ensure(len(paths)==36 and len(holds)==8 and len(ex)==7,'case count')
    n = ordinary['net']
    f = fixed['net']
    complete = f is not None and n is not None
    btc = holds['standard','btc']['net']
    first = holds['standard','first']['net']
    stress,sale15,lower = [paths['renew',cost,'']['net'] for cost in ('stress','sale15','lower')]
    diff = n-f if complete else None
    worst = min(ex) if None not in ex else None
    def gt(a,b=0):
        return a>b if None not in (a,b) else None
    checks = dict(adequate=coverage_info['adequate'],
                  all_known=all(x['net'] is not None for x in list(paths.values())+list(holds.values())),
                  any_extension=ordinary['extensions']>0,
                  fewer_sales=ordinary['sales']<fixed['sales'] if complete else None,
                  lower_friction=ordinary['friction']<fixed['friction'] if complete else None,
                  beat_cash=gt(n),beat_fixed=gt(n,f),beat_btc=gt(n,btc),beat_first=gt(n,first),
                  stress_positive=gt(stress),sale15_positive=gt(sale15),
                  drop_best_sale=gt(ordinary['without_sale']),drop_best_asset=gt(ordinary['without_asset']),
                  drop_best_month=gt(ordinary['without_month']),exclusions_positive=gt(worst))
    threshold = ordinary['sales']>=100
    qualifies = all(checks.values()) and (window!='full' or threshold)
    result = dict(net=n,sales=ordinary['sales'],extensions=ordinary['extensions'],
                  extended_sales=ordinary['extended_sales'],fixed_net=f,fixed_sales=fixed['sales'],
                  hold_btc=btc,first_hold=first,stress_net=stress,sale15_net=sale15,lower_net=lower,
                  net_difference=diff,gross_change=ordinary['raw']-fixed['raw'] if complete else None,
                  friction_saved=fixed['friction']-ordinary['friction'] if complete else None,
                  extension_delta=ordinary['extension_delta'],
                  remainder=diff-ordinary['extension_delta'] if complete else None,
                  worst_exclusion=worst,positive_exclusions=sum(gt(z) is True for z in ex),
                  unpriced_exclusions=ex.count(None),at_least_100=threshold,passes=qualifies,**checks)
    if complete:
        ensure(diff==result['gross_change']+result['friction_saved'],'inconsistent decomposition')
    return result

def exposure(series, sales, r, rate, start, end):
    completed = list(sales)
    if r['unpriced_at'] is not None:
        completed.append(dict(symbol=r['open_symbol'],entry=r['open_entry'],stake=r['open_stake'],
                              exit=None,raw=None,cash=None))
    before = CAPITAL
    events = []
    for rec in completed:
        size = rec['stake']
        idle = before-size-RATES[rate][1]
        i = (rec['entry']-ORIGIN)//3600
        j = ((rec['exit'] or (r['unpriced_at']-3600))-ORIGIN)//3600
        prices = series[rec['symbol']][0]
        peak = max(range(i,j+1),key=prices.__getitem__)
        peak_value = int(size*(prices[peak]/prices[i]))
        sale_value = size+rec['raw'] if rec['exit'] is not None else None
        events.append(dict(symbol=rec['symbol'],entry=at(i),stake=size,idle_cash=idle,
                           last_known=at(j),priced_opens=j-i+1,peak_open_time=at(peak),
                           peak_open_value=peak_value,peak_open_share=round(peak_value/(idle+peak_value),10),
                           above_10_open=bool(peak_value*9>idle),exit=rec['exit'],
                           sale_value=sale_value,sale_share=round(sale_value/(idle+sale_value),10)
                           if sale_value is not None else None,
                           above_10_sale=bool(sale_value*9>idle) if sale_value is not None else None))
        before = rec['cash']
    independent = stats(series,sales,r,rate)
    ensure(sum(ev['priced_opens'] for ev in events)==independent['open_marks'],'exposure duration')
    ensure(sum(ev['above_10_sale'] or 0 for ev in events)==independent['high_sales'],'sale exposure')
    ensure(any(ev['above_10_open'] for ev in events)==bool(independent['high_opens']),'open exposure')
    paid = r['open_stake']+RATES[rate][1] if r['unpriced_at'] is not None else 0
    r.update(open_paid=paid,total_paid=r['paid']+paid,terminal_cash=CAPITAL+r['net'] if r['net'] is not None else None,
             start_cash=CAPITAL,skipped_reviews=(end-start)//6-r['reviews'],
             max_open_share=max((t['peak_open_share'] for t in events),default=None),
             max_sale_share=max((t['sale_share'] for t in events if t['exit'] is not None),default=None),
             positions_above_10=sum(t['above_10_open'] for t in events),
             sales_above_10=sum(t['above_10_sale'] or 0 for t in events),
             elapsed_hours_to_100=(r['close_100']-at(start))//3600 if r['close_100'] else None)
    return events


