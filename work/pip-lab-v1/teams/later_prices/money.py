"""Fixed calendar accounting. All counts count sales. All cash in integer microdollars."""
from math import floor, isfinite
from local import MONTHS, check, ym
from schedule import complete

RATES={'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}
SIZE={'small':(8_000_000,620_000,820_000),'scaled':(40_000_000_000,3_100_000_000,4_100_000_000)}


def profit(p,ratio,q,f):
    check(isfinite(ratio) and ratio>0 and p>0 and 0<=q<=1_000_000 and f>=0)
    return floor(p*((1_000_000-q)/1_000_000)**2*ratio)-p-2*f


def funds(events,net,size,f,omit=()):
    opening,p,ceiling=size
    balance=peak=opening
    failure=None
    count=draw=0
    for i,(trade,v) in enumerate(zip(events,net,strict=True)):
        if i in omit:
            continue
        room=min(balance//10,ceiling)
        if p+2*f>room:
            failure=dict(decision=trade[0],before=balance,required=p+2*f,capacity=room)
            break
        balance+=v
        check(balance>=0)
        count+=1
        peak=max(peak,balance)
        draw=max(draw,peak-balance)
    return dict(failure=failure,n=count,funded_change=balance-opening,draw=draw,
                end=None if failure else balance)


def statements(identity,events,net,size,f):
    start,p,_=size
    settled=cash=start
    monthly=[]
    for k in MONTHS[identity['window']]:
        buys=[i for i,e in enumerate(events) if ym(e[2])==k]
        exits=[i for i,e in enumerate(events) if ym(e[3])==k]
        debit=(p+f)*len(buys)
        credit=sum(p+f+net[i] for i in exits)
        cash+=credit-debit
        change=sum(net[i] for i in exits)
        carry=(p+f)*sum(ym(e[2])<=k<ym(e[3]) for e in events)
        check(carry in (0,p+f) and cash+carry==settled+change,'payment reconciliation')
        monthly.append(dict(**identity,month=k,opening=settled,n=len(exits),net=change,end=settled+change,
                            debits=debit,credits=credit,cash_end=cash,open_cost=carry))
        settled+=change
    check(settled==cash==start+sum(net) and sum(m['n'] for m in monthly)==len(events))
    return monthly


def single(data,window,case,rate):
    check(complete(data),'unknown purchase, sale or passive quote')
    identity=dict(window=window,case=case,rate=rate)
    size=SIZE[case]
    start,p,ceiling=size
    q,f=RATES[rate]
    events=data['events']
    ratios=[float.fromhex(e[5]) for e in events]
    net=[profit(p,x,q,f) for x in ratios]
    gross=sum(profit(p,x,0,0) for x in ratios)
    check(p+2*f<=min(ceiling,start//10))
    sol=profit(p,float.fromhex(data['sol_ratio']),q,f)
    whole=funds(events,net,size,f)
    monthly=statements(identity,events,net,size,f)
    best=max([0,*net])
    best_month=max([0,*[m['net'] for m in monthly]])
    win_month=next((m['month'] for m in monthly if m['net']==best_month and best_month>0),None)
    skip_sale=[net.index(best)] if best else []
    skip_month=[i for i,e in enumerate(events) if ym(e[3])==win_month]
    sale_cut=funds(events,net,size,f,skip_sale)
    month_cut=funds(events,net,size,f,skip_month)
    check(sum(net[i] for i in skip_sale)==best and sum(net[i] for i in skip_month)==best_month)
    high=equity=start
    draw=0
    for value in net:
        equity+=value
        high=max(high,equity)
        draw=max(draw,high-equity)
    failure=whole['failure']
    check(whole['funded_change']==sum(net[:whole['n']]))
    check(failure or (whole['draw']==draw and equity==whole['end']))
    total=sum(net)
    debits=(p+f)*len(events)
    fixed=2*f*len(events)
    check(sum(m['credits'] for m in monthly)==debits+total and sum(m['debits'] for m in monthly)==debits)
    account=dict(**identity,start=start,principal=p,ceiling=ceiling,n=len(events),gross=gross,
                 proportional_only=total+fixed,fixed_only=gross-fixed,net=total,debits=debits,credits=debits+total,
                 wins=sum(v>0 for v in net),stops=sum(e[4]=='stop' for e in events),draw=draw,sol=sol,
                 budget_end=whole['end'],first_block=failure['decision'] if failure else None,best_sale=best,
                 no_sale_net=total-best,no_sale_n=len(net)-len(skip_sale),best_month=best_month,
                 no_month_net=total-best_month,no_month_n=len(net)-len(skip_month),
                 above_one=sum(100*m['net']>m['opening'] for m in monthly),
                 above_fixed=sum(m['net']*100>start for m in monthly),
                 positive_months=sum(m['net']>0 for m in monthly),negative_months=sum(m['net']<0 for m in monthly),
                 at_least_ten_thousand=sum(m['net']>=10_000_000_000 for m in monthly))
    result=dict(account=account,monthly=monthly,changes=net,funded=whole['n'],no_sale_end=sale_cut['end'],
                no_month_end=month_cut['end'],funded_change=whole['funded_change'])
    per_name={}
    for e,v in zip(events,net,strict=True):
        per_name[e[1]]=per_name.get(e[1],0)+v
    extras=dict(full=whole,omit_sale=sale_cut,omit_month=month_cut,
                omitted_decision=events[skip_sale[0]][0] if skip_sale else None,omitted_month=win_month,
                months_at_least_one=sum(100*m['net']>=m['opening'] for m in monthly),
                months_at_least_one_fixed=sum(100*m['net']>=start for m in monthly),
                all_months_one=not failure and all(m['net']*100>=m['opening'] for m in monthly),
                all_months_one_fixed=not failure and all(m['net']*100>=start for m in monthly),
                net_by_name=per_name,fixed=fixed,proportional=gross-total-fixed,sol_end=start+sol,
                compatible_original_size=p<=620000 and p+2*f<=820000)
    return result,extras


def all_cases(data,window):
    results,details,gates={},{},{}
    for case in SIZE:
        for rate in RATES:
            key=case+'|'+rate
            results[key],details[key]=single(data,window,case,rate)
        a=results[case+'|standard']
        s=a['account']
        high=results[case+'|higher']['account']
        tests=dict(funded=s['budget_end'] is not None,hundred=a['funded']>=100,
                   cash=s['budget_end'] is not None and s['net']>0,
                   beats_sol=s['budget_end'] is not None and s['net']>s['sol'],
                   no_sale=a['no_sale_end'] is not None and s['no_sale_net']>0,
                   higher=high['budget_end'] is not None and high['net']>0)
        gates[case]=dict(checks=tests,passed=all(tests.values()))
    return results,dict(cases=details,tests=gates)
