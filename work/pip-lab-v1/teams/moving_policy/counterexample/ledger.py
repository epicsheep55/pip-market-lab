"""Independent paper ledger. Run decisions before same-hour execution, settle by sale month."""
from sources import *
from collections import namedtuple

Policy=namedtuple('Policy','initial fixed flat_limit')
NATIVE=Policy(OLD,NOMINAL,None)

def budget(policy,case,equity,cash,fee):
    must(case in SIZING and type(equity)==int and type(cash)==int and min(equity,cash)>=0)
    amount=policy.fixed if case=='flat' else (equity*775//10000)//CENT*CENT
    ceiling=min(equity//10,cash)
    if case=='flat' and policy.flat_limit is not None:
        ceiling=min(ceiling,policy.flat_limit)
    max_principal=max(0,(ceiling-2*fee)//CENT*CENT)
    why='minimum' if amount<LOW else 'limit' if amount>max_principal else 'bought'
    must((why=='bought')==(LOW<=amount and amount+2*fee<=ceiling),'ticket threshold')
    if case=='moving':
        must(amount*400<=31*equity<(amount+CENT)*400,'cent floor')
    return amount,max_principal,why

def prices(principal,ratio,rate):
    q,fee=FEES[rate]
    must(type(principal)==int and principal>0 and math.isfinite(ratio) and ratio>0,'invalid price')
    # Preserve the specified binary64 order before converting to microdollars.
    factor=(MICRO-q)/MICRO
    proceeds=math.floor(principal*(factor**2)*ratio)
    gross=math.floor(principal*ratio)-principal
    return principal+fee,proceeds-fee,gross

def sol(controls,first,last,policy,rate):
    entry=controls[first]['first']
    exit_price=controls[last]['last']
    must(min(entry,exit_price)>0 and controls[first]['symbol']==controls[last]['symbol']=='SOLUSDT')
    fee=FEES[rate][1]
    must(budget(policy,'flat',policy.initial,policy.initial,fee)[2]=='bought')
    debit,credit,gross=prices(policy.fixed,exit_price/entry,rate)
    return dict(entry=window(first)[0]+H,exit=window(last)[1]-H,entry_price=entry,exit_price=exit_price,
           symbol='SOLUSDT',stake=policy.fixed,net=credit-debit,debit=debit,credit=credit,gross=gross,
           ending=policy.initial+credit-debit,charges=gross-credit+debit)

def trade_vector(row):
    return [row[k] for k in ('decision','symbol','entry','observed','kind')]+[row['ratio'].hex()]+[
           row[k] for k in ('settled_before','stake','debit','receipt','gross','net','settled_after')]

def run(policy,case,rate,labels,choices,events):
    # Complete coverage is a precondition for a score. A gap must not become a skipped opportunity.
    must(labels and all(y==following(x) for x,y in zip(labels,labels[1:])))
    first,right=stamp(labels[0]),stamp(following(labels[-1]))
    steps={t:[] for t in range(first,right,6*H)}
    starts={}
    for e in events:
        t,a,b=e['decision'],e['entry'],e['observed']
        must(t in steps and t%(6*H)==0 and t not in starts and a==t+H and a<=b<right)
        must(e['symbol'] in SYMBOLS and e['kind'] in ('time','stop') and e['ratio'] is not None,'missing price')
        must(e['role']==choices[month(t)] and e['role'] in ROLE,'wrong role')
        starts[t]=e
        steps.setdefault(a,[]).append(('debit',t))
        steps.setdefault(b,[]).append(('credit',t))
    visits=defaultdict(list)
    for t in sorted(steps):
        visits[month(t)].append(t)
    cash=settled=policy.initial
    fee=FEES[rate][1]
    open_order=None
    block=None
    positions=[]
    audits=[]
    months=[]
    extras=[]
    funding=[]
    for label in labels:
        opening=settled
        free=cash
        carried_in=bool(open_order)
        r=choices[label]
        bought=sold=outgo=income=earned=months_crossed=0
        for t in visits[label]:
            if t%(6*H)==0:
                selected=starts.get(t)
                detail=dict(month=label,decision=t,role=r,scheduled=int(bool(selected)),
                       symbol=selected['symbol'] if selected else None,
                       held_role=open_order['role'] if open_order else None,source_unavailable=0,
                       prior_settled=settled,free_before=cash,request=None)
                if not r:
                    action='cash'
                elif open_order:
                    action='overlap' if selected else 'occupied'
                elif not selected:
                    action='no_start'
                else:
                    must(cash==settled)
                    stake,limit,action=budget(policy,case,settled,cash,fee)
                    detail['request']=stake
                    funding.append(dict(decision=t,opening=settled,free_before=cash,fee_each=fee,stake=stake,
                              max_principal=limit,headroom=limit-stake,all_in=stake+2*fee,
                              cash_after_reserve=cash-stake-2*fee,tenth_after_reserve=settled//10-stake-2*fee,
                              action=action))
                    if action=='bought':
                        open_order=dict(role=r,decision=t,symbol=selected['symbol'],entry=t+H,fee=fee,
                                  stake=stake,settled_before=settled)
                    else:
                        block=t
                audits.append(dict(**detail,action=action))
                if block is not None:
                    break
            # Disallow a same-hour sale from freeing the preceding decision.
            for kind,d in steps[t]:
                if not open_order or d!=open_order['decision']:
                    continue
                p=open_order
                if kind=='debit':
                    must(t==p['entry'] and cash==settled)
                    cash-=p['stake']+fee
                    must(cash>=fee)
                    p.update(debit=p['stake']+fee,available_open=cash)
                    bought+=1
                    outgo+=p['debit']
                else:
                    event=starts[d]
                    debit,receipt,gross=prices(p['stake'],event['ratio'],rate)
                    must(p['debit']==debit and event['observed']==t and t>=p['entry'])
                    net=receipt-debit
                    sold+=1
                    earned+=net
                    income+=receipt
                    months_crossed+=int(month(p['entry'])!=label)
                    cash+=receipt
                    settled+=net
                    must(cash==settled and cash>=0)
                    p.update(observed=t,kind=event['kind'],receipt=receipt,ratio=event['ratio'],
                             credit=receipt+fee,net=net,gross=gross,fees=gross-net,settled_after=settled)
                    positions.append(p)
                    open_order=None
        if block is not None:
            break
        live_debit=open_order['debit'] if open_order else 0
        must(settled==opening+earned==cash+live_debit and cash==free-outgo+income,'month balance')
        months.append(dict(month=label,opening=opening,buys=bought,n=sold,net=earned,end=settled,
                       debits=outgo,credits=income,cash_end=cash,open_cost=live_debit))
        extras.append(dict(month=label,role=r,opening_cash=free,carry_in=int(carried_in),
                       carry_out=int(bool(open_order)),carried_role=open_order['role'] if open_order else None,
                       from_prior_month=months_crossed))
    must(not open_order,'unresolved position')
    must(all(x['observed']<y['decision'] for x,y in zip(positions,positions[1:])),'overlap')
    must(policy.initial+sum(p['net'] for p in positions)==cash==settled)
    if block is None:
        must(len(audits)==(right-first)//(6*H) and len(months)==len(labels))
        must(sum(m['net'] for m in months)==settled-policy.initial)
    return dict(block=block,positions=positions,reviews=audits,months=months,extras=extras,
                funding=funding,booked=settled-policy.initial)

def metrics(book,policy,rate):
    closed=book['positions']
    peak=policy.initial
    worst=0
    for e in closed:
        peak=max(peak,e['settled_after'])
        worst=max(worst,peak-e['settled_after'])
    fixed=len(closed)*2*FEES[rate][1]
    total=sum(p['gross'] for p in closed)
    principals=[p['stake'] for p in closed]
    debits=sum(p['debit'] for p in closed)
    credits=sum(p['receipt'] for p in closed)
    must(credits-debits==book['booked'])
    return dict(n=len(closed),wins=sum(p['net']>0 for p in closed),stops=sum(p['kind']=='stop' for p in closed),
       gross=total,fixed=fixed,proportional=total-book['booked']-fixed,debits=debits,credits=credits,draw=worst,
       minimum=min(principals,default=None),maximum=max(principals,default=None),first_block=book['block'])

def funded_max(events):
    # Hindsight may skip any interval but cannot reuse the decision of a same-hour sale.
    finish=-1
    take=[]
    for e in sorted(events,key=lambda row:(row['observed'],row['decision'])):
        if e['decision']>finish:
            finish=e['observed']
            take.append(e['decision'])
    return len(take)

def best_sale(closed):
    return min((p for p in closed if p['net']>0),default=None,key=lambda p:(-p['net'],p['decision']))

def reductions(book):
    sales=book['positions']
    top=best_sale(sales)
    amounts=Counter()
    for p in sales:
        amounts[p['symbol']]+=p['net']
    by_month={r['month']:r['net'] for r in book['months']}
    asset=max([0,*amounts.values()])
    best_month=max([0,*by_month.values()])
    return dict(net_by_asset=dict(amounts),sale_count_by_asset=dict(Counter(p['symbol'] for p in sales)),
           best_asset=sorted(k for k,v in amounts.items() if v==asset and asset>0),
           best_month=sorted(k for k,v in by_month.items() if v==best_month and best_month>0),
           strongest_sale=top,retained_others_after_sale=book['booked']-(top['net'] if top else 0),
           retained_others_after_asset=book['booked']-asset,
           retained_others_after_month=book['booked']-best_month)

def check_horizon(policy,case,rate,labels,choices,events,book,benchmark):
    outcome=metrics(book,policy,rate)
    outcome['sol']=benchmark['net']
    if book['block'] is not None:
        outcome.update(dict.fromkeys(('net','end','best','best_decision','no_best_net','no_best_n',
                                      'no_best_block','four','ten','positive','negative')))
        return outcome,dict(benchmark=benchmark,covered=False)
    top=best_sale(book['positions'])
    omit=top['decision'] if top else None
    remains=[e for e in events if e['decision']!=omit]
    replay=run(policy,case,rate,labels,choices,remains)
    outcomes=[m['net'] for m in book['months']]
    outcome.update(net=book['booked'],end=policy.initial+book['booked'],best=top['net'] if top else 0,
                   best_decision=omit,no_best_net=replay['booked'] if replay['block'] is None else None,
                   no_best_n=len(replay['positions']),no_best_block=replay['block'],
                   four=sum(v>=4000*MICRO for v in outcomes),ten=sum(v>=10000*MICRO for v in outcomes),
                   negative=sum(v<0 for v in outcomes),positive=sum(v>0 for v in outcomes))
    retained=reductions(book)
    if case=='flat' and replay['block'] is None:
        must(outcome['no_best_net']==retained['retained_others_after_sale'],'flat winner difference')
    lots=[trade_vector(p) for p in replay['positions']]
    pairs={p['decision']:p for p in book['positions']}
    changed=sum(p['stake']!=pairs[p['decision']]['stake'] for p in replay['positions'])
    must([t[0] for t in lots]==[e['decision'] for e in remains[:len(lots)]])
    analysis=dict(benchmark=benchmark,covered=True,static=retained,resized_n=changed,resized_ledger=lots,
        ceiling=funded_max(events),monthly_target_shortfalls=[4000*MICRO-v for v in outcomes],
        earnings_above_48000=outcome['net']-48000*MICRO,
        positive_net_after_best=outcome['no_best_net'] is not None and outcome['no_best_net']>0)
    return outcome,analysis
