"""Independent hourly cash accounting. Never import either lead portfolio."""
from chronicle import *

def finance(balance,free,sizing,fee):
    need(balance>=0 and free>=0 and sizing in SIZES)
    stake=620_000 if sizing=='Flat' else (balance*775//10_000//10000)*10000
    if stake<420_000:
        return stake,'minimum'
    if (stake+2*fee)*10>balance or stake+2*fee>free:
        return stake,'limit'
    return stake,'bought'

def labels(choices,policy):
    need(policy in POLICIES)
    if policy=='Role11':
        return dict.fromkeys(choices,11)
    if policy=='Matched11':
        return {k:11*int(r!=0) for k,r in choices.items()}
    return dict(choices)

def opportunity_table(events):
    table={}
    gaps={}
    for i in ROLES:
        for e in events[i]:
            t=e['decision']
            need(i not in gaps and (t,i) not in table and e['entry']==t+H and e['observed']>=t+H)
            table[t,i]=e
            if e['kind']=='unpriced':
                gaps[i]=e['observed']
    return table,gaps

def ceiling(table,policy):
    intervals=[]
    for (d,i),e in table.items():
        if policy[month(d)]==i and e['kind'] in ('time','stop'):
            intervals.append((e['observed'],d,i))
    chosen=[]
    last=-1
    for close,d,i in sorted(intervals):
        if d>last:
            chosen.append([d,close,i])
            last=close
    # A second proof computes maximum cardinality via the last settlement recurrence.
    from bisect import bisect_left
    finishes=[]
    value=[0]
    for close,d,i in sorted(intervals):
        prior=bisect_left(finishes,d)
        value.append(max(value[-1],1+value[prior]))
        finishes.append(close)
    need(value[-1]==len(chosen))
    return dict(admitted=len(intervals),max_sales=len(chosen),stops=sum(table[d,i]['kind']=='stop'
            for _,d,i in intervals),kept=chosen,deficit=max(0,100-len(chosen)))

def run_account(phase,choices,table,gaps,policy,size,cost,check_until=None):
    roles=labels(choices,policy)
    left=ts(min(roles))
    right=ts(shift(max(roles),1))
    key=dict(group='majors',phase=phase,policy=policy,sizing=size,cost=cost)
    fee=TERMS[cost][1]
    equity=free=high=START
    worst=0
    frac=0.
    positions=[]
    reviews=[]
    totals=[]
    opened=None
    loss=None
    for label in sorted(roles):
        start=ts(label)
        stop=ts(shift(label,1))
        i=roles[label]
        before=equity if not loss else None
        paid=received=closed=purchases=carried=exposure=blocked=gain=0
        for t in range(start,stop,H):
            if t%(6*H)==0:
                event=table.get((t,i))
                unavailable=i in gaps and t>gaps[i]
                row=dict(**key,month=label,decision=t,role=i,
                         scheduled=int(event is not None),symbol=event['symbol'] if event else None,
                         held_role=opened['role'] if opened else None,source_unavailable=int(unavailable),
                         prior_settled=equity if not loss else None,free_before=free if not loss else None)
                request=None
                if loss:
                    action='halted'
                elif not i:
                    action='cash'
                elif opened:
                    action='overlap' if event else 'occupied'
                elif unavailable:
                    loss=dict(kind='source_censored',time=t,role=i,original_gap=gaps[i])
                    action='censored'
                elif not event:
                    action='no_start'
                else:
                    request,action=finance(equity,free,size,fee)
                    if action=='bought':
                        if event['kind']=='no_entry':
                            action='no_entry'
                        else:
                            need(free==equity)
                            opened=dict(**key,role=i,decision=t,symbol=event['symbol'],entry=t+H,observed=None,
                                    kind=None,stake=request,settled_before=equity,fee=fee,debit=request+fee,
                                    available_open=free-request-fee,ratio=None,gross=None,fees=None,
                                    credit=None,receipt=None,net=None,settled_after=None)
                            positions.append(opened)
                    else:
                        blocked+=1
                reviews.append(dict(**row,request=request,action=action))
                if check_until==t:
                    return reviews,positions,equity,free
            if not opened or t<opened['entry'] or loss:
                continue
            if t==opened['entry']:
                purchases+=1
                paid+=opened['debit']
                free-=opened['debit']
                need(free==opened['available_open'] and free>=fee)
            # The original entry role alone owns the exit.
            src=table[opened['decision'],opened['role']]
            if t==src['observed'] and src['kind']=='unpriced':
                opened.update(kind='unpriced',observed=t)
                loss=dict(kind='open_position',time=t,role=opened['role'],symbol=opened['symbol'],
                          entry=opened['entry'],stake=opened['stake'])
                continue
            exposure+=1
            if t<src['observed']:
                continue
            need(t==src['observed'] and src['kind'] in ('time','stop'))
            credit,gross,net=debit_credit(opened['stake'],src['ratio'],cost)
            closed+=1
            carried+=int(opened['entry']<start)
            gain+=net
            received+=credit-fee
            free+=credit-fee
            equity+=net
            need(free==equity and equity>=0)
            opened.update(observed=t,kind=src['kind'],ratio=src['ratio'],gross=gross,fees=gross-net,
                          credit=credit,receipt=credit-fee,net=net,settled_after=equity)
            high=max(high,equity)
            worst=max(worst,high-equity)
            frac=max(frac,100*(high-equity)/high)
            opened=None
        need(free+(opened['debit'] if opened else 0)==equity)
        status='unknown' if loss else 'gain' if gain>0 else 'loss' if gain<0 else 'flat'
        totals.append(dict(**key,month=label,role=i,status=status,opening_settled=before,purchases=purchases,
              sales=closed,known_net=gain,net=None if loss else gain,ending_settled=None if loss else equity,
              available=None if loss else free,debits=paid,receipts=received,open_at_end=int(bool(opened)),
              carried_role=opened['role'] if opened else None,from_prior_month=carried,
              exposed_hours=exposure,blocked=blocked))
    need(not opened or loss)
    ends=[p for p in positions if p['net'] is not None]
    assets=Counter()
    for row in ends:
        assets[row['symbol']]+=row['net']
    stakes=[p['stake'] for p in positions]
    net=equity-START
    need(net==sum(assets.values()))
    actions=Counter(x['action'] for x in reviews)
    bymonth=Counter(x['status'] for x in totals)
    path=[roles[k] for k in sorted(roles)]
    swaps=[(u,v) for u,v in zip(path,path[1:]) if u!=v]
    result=dict(**key,complete=not loss,final=None if loss else equity,net=None if loss else net,
        booked=net,available=free,unresolved=loss,missing=len(positions)-len(ends),
        source_censored=actions['censored'],outside_after_reserve=free-(fee if opened else 0),
        paid=sum(m['debits'] for m in totals),closed_credits=sum(m['receipts'] for m in totals),
        gross=sum(p['gross'] for p in ends),fees=sum(p['fees'] for p in ends),purchases=len(positions),
        sales=len(ends),wins=sum(p['net']>0 for p in ends),stop_sales=sum(p['kind']=='stop' for p in ends),
        stake_min=min(stakes,default=None),stake_max=max(stakes,default=None),
        stakes_above_62=sum(s>620000 for s in stakes),stakes_below_62=sum(s<620000 for s in stakes),
        stake_total=sum(stakes),count_by_asset=dict(Counter(p['symbol'] for p in ends)),
        per_asset=dict(assets),distinct=len(assets),reviews=len(reviews),actions=dict(actions),
        scheduled=sum(r['scheduled'] for r in reviews),rejected=sum(m['blocked'] for m in totals),
        peak=high,drawdown=worst,drawdown_pct=round(frac,9),
        without_best=None if loss else net-max([0]+[p['net'] for p in ends]),
        without_asset=None if loss else net-max([0]+list(assets.values())),
        without_month=None if loss else net-max([0]+[m['known_net'] for m in totals]),
        winning_months=bymonth['gain'],losing_months=bymonth['loss'],flat_months=bymonth['flat'],
        unknown_months=bymonth['unknown'],exposed_hours=sum(m['exposed_hours'] for m in totals),
        span_hours=(right-left)//H,cross_month_sales=sum(m['from_prior_month'] for m in totals),
        months=totals,switches=len(swaps),direct_switches=sum(bool(x and y) for x,y in swaps),
        to_cash=sum(not y for x,y in swaps),from_cash=sum(not x for x,y in swaps),cash_months=path.count(0))
    need(START+result['closed_credits']-result['paid']==free)
    need(result['gross']-result['fees']==net and len(reviews)==(right-left)//(6*H))
    return result,positions,reviews

def passive(tape,left,right,cost):
    s='SOLUSDT'
    buy,sell=left+H,right-H
    a,b=tape[s][buy][0],tape[s][sell][0]
    _,gross,net=debit_credit(620000,b/a,cost)
    return dict(cash=START,sol_net=net,sol_final=START+net,sol_gross=gross,sol_costs=gross-net,
        entry=buy,exit=sell,entry_price=a,exit_price=b,symbol=s,stake=620000)

def decision(items,sol,cost,phase):
    base=items['Monthly','Growth']
    need(all(x['complete'] for x in items.values()),'inconclusive book')
    d={'cash':base['net'],'sol':base['net']-sol['sol_net'],
       'flat':base['net']-items['Monthly','Flat']['net'],
       'matched11':base['net']-items['Matched11','Growth']['net'],
       'role11':base['net']-items['Role11','Growth']['net']}
    checks=dict(**d,without_best=base['without_best'],without_asset=base['without_asset'],sales=base['sales']-99)
    if phase=='validation':
        del checks['sales']
    failed=[key for key,n in checks.items() if n<=0]
    return dict(differences=d,failed=failed,unknown=[],passed=not failed,sensitivity_only=(cost=='lower'))

def process(old,base,tape,mood,left,right,phase):
    events,counts,signals,starts=base
    choices,scores,contrasts=choose(old,events,left,right,phase)
    table,gaps=opportunity_table(events)
    need(not gaps and len(table)==len(starts),'inconclusive schedule')
    caps={p:ceiling(table,labels(choices,p)) for p in POLICIES}
    results,positions,reviews,months_out=[],[],[],[]
    controls,tests,bridges={},{},{}
    for cost in TERMS:
        items={}
        for p in POLICIES:
            for size in SIZES:
                rec,buys,trail=run_account(phase,choices,table,gaps,p,size,cost)
                need(rec['sales']<=caps[p]['max_sales'],'schedule ceiling')
                items[p,size]=rec
                results.append(rec)
                positions.extend(buys)
                reviews.extend(trail)
                months_out.extend(rec['months'])
        controls[cost]=passive(tape,left,right,cost)
        tests[cost]=decision(items,controls[cost],cost,phase)
        a,b,c,d=[items[p,size]['net'] for p,size in [('Role11','Flat'),('Matched11','Flat'),
                                                       ('Monthly','Flat'),('Monthly','Growth')]]
        bridges[cost]=dict(total=d-a,timing=b-a,roles=c-b,sizing=d-c)
    calendars={i:dict(audit=dict(counts[i]),duration=HOLD[i-1],role=i,events=events[i],
                earliest=left,right=right) for i in ROLES}
    return dict(phase=phase,choices=choices,scores=scores,contrasts=contrasts,caps=caps,accounts=results,
                positions=positions,reviews=reviews,months=months_out,controls=controls,tests=tests,
                bridges=bridges,calendars=calendars,signals=signals,perturbations=perturb(old,base,tape,mood,left,right,phase))
