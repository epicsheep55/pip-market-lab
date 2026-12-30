"""Transaction-level bookkeeping and separate cash movement by calendar month."""
from collections import Counter
import math
from history import check, H, EDGES, MONTHS, FEES, start, label

FIELDS=('decision','symbol','entry','sale','reason','ratio_hex','opening','principal','debit',
        'credit','gross','net','end')
MONEY=('net','end','sol','best','best_decision','no_best_net','no_best_n','no_best_block',
       'four','ten','negative','positive')
PRINCIPAL_FLOOR=420_000
FIXED_CEILING=4_100_000_000
DOLLAR=1_000_000


def desired(mode,amount,balance):
    check(mode in ('moving','flat'),'sizing')
    return amount if mode=='flat' else (balance*775//100_000_000)*10_000


def funds(mode,ticket,balance,fee):
    outlay=ticket+2*fee
    return (ticket>=PRINCIPAL_FLOOR and outlay<=balance//10 and outlay<=balance
            and (mode!='flat' or outlay<=FIXED_CEILING))


def execute(event,opening,principal,rate):
    q,f=FEES[rate]
    price=event['ratio']
    check(math.isfinite(price) and price>0 and event['kind'] in ('stop','time','passive'),
          'missing sale evidence')
    debit=principal+f
    proceeds=math.floor(principal*((1_000_000-q)/1_000_000)**2*price)
    credit=proceeds-f
    gross=math.floor(principal*price)-principal
    net=credit-debit
    ending=opening+net
    check(ending==opening-debit+credit and gross>=net+2*f,'unbalanced sale')
    return dict(decision=event['decision'],symbol=event['symbol'],entry=event['entry'],
                sale=event['observed'],reason=event['kind'],ratio_hex=price.hex(),
                opening=opening,principal=principal,debit=debit,credit=credit,
                gross=gross,net=net,end=ending)


def ledger(events,mode,rate,initial,fixed,omit=None):
    # The sealed clock consists solely of non-overlapping, already priced round trips.
    bank=initial
    sold=[]
    busy=-1
    for event in events:
        if event['decision']==omit:
            continue
        d=event['decision']
        check(busy<d and d+H==event['entry']<=event['observed'],'overlapping sale clock')
        ticket=desired(mode,fixed,bank)
        if not funds(mode,ticket,bank,FEES[rate][1]):
            return sold,d
        lot=execute(event,bank,ticket,rate)
        sold.append(lot)
        bank=lot['end']
        busy=lot['sale']
    check(bank==initial+sum(o['net'] for o in sold),'closed-sale identity')
    return sold,None


def months(starting,labels,lots,blocked):
    result=[]
    bank=liquid=starting
    for month in labels:
        if blocked is not None and label(blocked)<=month:
            break
        purchases=[r for r in lots if label(r['entry'])==month]
        exits=[r for r in lots if label(r['sale'])==month]
        debits=sum(r['debit'] for r in purchases)
        credits=sum(r['credit'] for r in exits)
        net=sum(r['net'] for r in exits)
        held=[r for r in lots if label(r['entry'])<=month<label(r['sale'])]
        check(len(held)<=1,'multiple outstanding purchases')
        cost=sum(r['debit'] for r in held)
        liquid+=credits-debits
        end=bank+net
        check(end==liquid+cost and liquid>=0,'month-end cash reconciliation')
        result.append(dict(month=month,opening=bank,buys=len(purchases),n=len(exits),net=net,
                           end=end,debits=debits,credits=credits,cash_end=liquid,open_cost=cost))
        bank=end
    if blocked is None:
        check(liquid==bank and sum(r['n'] for r in result)==sum(r['buys'] for r in result)==len(lots),
              'missing terminal sale')
    return result


def drawdown(lots,initial):
    peak=initial
    peak_time=None
    draw=0
    draw_pct=0.
    record=None
    for r in lots:
        if r['end']>peak:
            peak=r['end']
            peak_time=r['sale']
        loss=peak-r['end']
        if loss>draw:
            draw=loss
            record=dict(peak_at=peak_time,peak=peak,
                        trough_at=r['sale'],trough=r['end'])
        draw_pct=max(draw_pct,100*loss/peak)
    return draw,draw_pct,record


def boundaries(lots,stats,initial,fee):
    series=[]
    bins=Counter(label(t) for r in lots for t in range(r['entry'],r['sale']+H,H))
    for row in stats:
        m=row['month']
        bought=[r for r in lots if label(r['entry'])==m]
        sold=[r for r in lots if label(r['sale'])==m]
        held=[r for r in lots if label(r['entry'])<=m<label(r['sale'])]
        held_in=[r for r in lots if label(r['entry'])<m<=label(r['sale'])]
        n=bins[m]
        principal=sum(r['principal'] for r in held)
        reserve=len(held)*fee
        check(principal+reserve==row['open_cost'],'carried principal')
        series.append(dict(month=m,first=bought[0]['principal'] if bought else None,
                           first_decision=bought[0]['decision'] if bought else None,
                           carried_from=held_in[0]['decision'] if held_in else None,
                           carried_to=held[0]['decision'] if held else None,holding=principal,
                           reserve=reserve,free=row['cash_end']-reserve,exposure=n,
                           cumulative=row['end']-initial,gross=sum(r['gross'] for r in sold),
                           fees=sum(r['gross']-r['net'] for r in sold)))
    return series


def hold(starting,fixed,rate,prices,stop):
    check(stop in (EDGES[3],EDGES[4]) and len(prices)==3,'passive horizon')
    sell=prices[1 if stop==EDGES[3] else 2]
    buy=prices[0]
    check(min(buy,sell)>0 and funds('flat',fixed,starting,FEES[rate][1]),'passive funding')
    event=dict(decision=EDGES[1],symbol='SOLUSDT',entry=EDGES[1]+H,observed=stop-H,
               kind='passive',ratio=sell/buy)
    return dict(**execute(event,starting,fixed,rate),buy_price=buy,sell_price=sell)


def strongest(rows):
    candidates=[row for row in rows if row['net']>0]
    if not candidates:
        return None
    return max(candidates,key=lambda r:(r['net'],-r['decision']))


def by_value(lots,lookup):
    bag=Counter()
    for r in lots:
        bag[lookup(r)]+=r['net']
    return dict(bag)


def prefix(schedule,mode,rate,stop,initial,fixed,all_sales,all_months,halt):
    trades=[r for r in all_sales if r['sale']<stop]
    stats=[m for m in all_months if start(m['month'])<stop]
    stamps=[r for r in schedule['events'] if r['decision']<stop]
    check(all(r['observed']<stop for r in stamps),'a retained phase boundary has an unsettled trade')
    blocked=halt if halt is not None and halt<stop else None
    passive=hold(initial,fixed,rate,schedule['prices'],stop)
    f=FEES[rate][1]
    principals=[r['principal'] for r in trades]
    draw,pct,drop=drawdown(trades,initial)
    net=sum(r['net'] for r in trades)
    gross=sum(r['gross'] for r in trades)
    flat_fees=2*f*len(trades)
    results=dict(n=len(trades),wins=sum(r['net']>0 for r in trades),
                 stops=sum(r['reason']=='stop' for r in trades),gross=gross,fixed=flat_fees,
                 proportional=gross-net-flat_fees,debits=sum(r['debit'] for r in trades),
                 credits=sum(r['credit'] for r in trades),draw=draw,minimum=min(principals,default=None),
                 maximum=max(principals,default=None),first_block=blocked)
    check(results['credits']-results['debits']==net,'sale receipts')
    diagnostics=dict(sol=passive,draw_pct=pct,draw_period=drop)
    if blocked is not None:
        results.update(dict.fromkeys(MONEY))
        results['sol']=passive['net']
        return results,diagnostics
    check(net==sum(m['net'] for m in stats) and initial+net==stats[-1]['end']==stats[-1]['cash_end'],
          'settled horizon')
    top=strongest(trades)
    omitted=top['decision'] if top else None
    revised,rejected=ledger(stamps,mode,rate,initial,fixed,omitted)
    adjusted=sum(r['net'] for r in revised) if rejected is None else None
    high=top['net'] if top else 0
    results.update(net=net,end=initial+net,sol=passive['net'],best=high,best_decision=omitted,
                   no_best_net=adjusted,no_best_n=len(revised),no_best_block=rejected,
                   four=sum(m['net']>=4000*DOLLAR for m in stats),
                   ten=sum(m['net']>=10000*DOLLAR for m in stats),
                   positive=sum(m['net']>0 for m in stats),negative=sum(m['net']<0 for m in stats))
    if mode=='flat' and rejected is None:
        check(adjusted==net-high,'fixed removal')
    names=by_value(trades,lambda r:r['symbol'])
    by_month={r['month']:r['net'] for r in stats}
    lookup={e['decision']:e for e in stamps}
    roles=by_value(trades,lambda r:lookup[r['decision']]['role'])
    sources=by_value(trades,lambda r:lookup[r['decision']]['phase'])
    check(net==sum(names.values())==sum(by_month.values())==sum(roles.values())==sum(sources.values()),'contribution sums')
    diagnostics.update(positive_sale_removed=net-high,asset_removed=net-max([0]+list(names.values())),
               month_removed=net-max([0]+list(by_month.values())),names=names,roles=roles,
               phase=sources,by_month=by_month,no_best=[[row[k] for k in FIELDS] for row in revised],
               months=len(stats),zero_count=sum(m['net']==0 for m in stats),
               worst_month=min(by_month,key=by_month.get),best_month=max(by_month,key=by_month.get),
               no_sale=sum(not m['n'] for m in stats),no_buy=sum(not m['buys'] for m in stats),
               above_cash=(net>0),above_sol=(net>passive['net']),cash=initial,
               no_best_sizing_effect=None if rejected is not None else adjusted-net+high,
               net_at_least_48000=net>=48000*DOLLAR,at_least_100_sales=len(trades)>=100,
               every_month_4000=(results['four']==len(stats)),every_month_10000=(results['ten']==len(stats)),
               average_4000=(net>=4000*DOLLAR*len(stats)),average_10000=(net>=10000*DOLLAR*len(stats)),
               purchase_total=sum(principals),closed_cash_flow=net,
               exposure=sum((o['sale']-o['entry'])//H+1 for o in trades),
               cross_month=sum(label(o['sale'])!=label(o['entry']) for o in trades),
               lowest_outside=min([initial]+[r['opening']-r['debit'] for r in trades]))
    return results,diagnostics


def pair(paths,rate,stop):
    moving,flat=[paths[mode+'|'+rate] for mode in ('moving','flat')]
    cutoff=EDGES[3] if stop=='year' else EDGES[4]
    if any(p[stop]['net'] is None for p in (moving,flat)):
        return None
    a,b=[{tuple(r[:6]):r[11] for r in p['trades'] if r[3]<cutoff} for p in (moving,flat)]
    both=a.keys()&b.keys()
    extra=sum(a[k] for k in a.keys()-b.keys())
    removed=sum(b[k] for k in b.keys()-a.keys())
    matched=sum(a[k]-b[k] for k in both)
    change=moving[stop]['net']-flat[stop]['net']
    check(change==matched+extra-removed,'sizing attribution')
    return dict(total=change,shared=len(both),on_shared=matched,moving_only=extra,flat_only=removed,
                moving_only_n=len(a)-len(both),flat_only_n=len(b)-len(both))


def account(schedule,mode,rate,initial,fixed):
    events=schedule['events']
    lots,halt=ledger(events,mode,rate,initial,fixed)
    monthly=months(initial,MONTHS,lots,halt)
    rows=[[r[k] for k in FIELDS] for r in lots]
    result=dict(trades=rows,monthly=monthly)
    report=dict(cash_movements=boundaries(lots,monthly,initial,FEES[rate][1]))
    for horizon,cutoff in zip(('year','full'),EDGES[-2:],strict=True):
        result[horizon],report[horizon]=prefix(schedule,mode,rate,cutoff,initial,fixed,lots,monthly,halt)
    return result,report


def run(schedule,initial,fixed):
    output={}
    checks={}
    for rate in FEES:
        for mode in ('flat','moving'):
            key=mode+'|'+rate
            output[key],checks[key]=account(schedule,mode,rate,initial,fixed)
    checks['differences']={r:{h:pair(output,r,h) for h in ('year','full')} for r in FEES}
    return output,checks
