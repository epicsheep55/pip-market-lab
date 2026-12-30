"""PIP-100. Decisions jump over an already committed trade. All amounts are integers."""
from collections import namedtuple
from datetime import datetime, timezone
from itertools import product

H=3_600
CLOCK=6*H
LIFE=48*H
USD=100_000_000_000
CENT=USD//100
MICRO=USD//1_000_000
START=8*USD
FEE=50_000*6_129
DEPOSIT=754_475*6_129
NAMES=('JUPUSDT','PYTHUSDT','RAYUSDT')
CASE=namedtuple('Costs','bp fee deposit')
COSTS={'standard':CASE(50,FEE,DEPOSIT),'stress':CASE(150,FEE,DEPOSIT),
       'existing':CASE(50,FEE,0),'free':CASE(0,0,0)}
BAR=namedtuple('Bar','open high low close')
WARM,START_DATE,SPLIT,END=[int(datetime(y,m,1,tzinfo=timezone.utc).timestamp())
                           for y,m in ((2024,3),(2024,4),(2025,8),(2026,12))]
WINDOWS={'continuous':(START_DATE,END),'first':(START_DATE,SPLIT),'second':(SPLIT,END)}
RULES=('recovery','continuation')
POLICIES=('fixed','fallback')
TRADE_KEYS='symbol decision entry entry_price deposit debit exit exit_price gross net duration reason'.split()
ACCOUNT_KEYS='status cash closing net fees deposits principal sales bought sold wins stops duration_hours enough_sales decisions'.split()


def require(b,label):
    if not b:
        raise ValueError('PIP-100 '+label)


def zero(names):
    return dict.fromkeys(names.split(),0)


def receipts(ticket,terms,entry=1,price=1):
    raw=ticket*10_000*(10_000-terms.bp)**2*price//(10_000**2*entry)
    return raw*MICRO


def gate(ticket,terms,fresh,cash):
    p=ticket*CENT
    setup=terms.deposit if fresh else 0
    due=p+terms.fee+setup
    a=receipts(ticket,terms)
    checks=dict(cap=due<=80*CENT,available=due<=cash,equity=10*due<=cash,
                reverse=100*(a-2*terms.fee)>=95*p,mark=min(97*p,100*a)-100*terms.fee>85*due)
    return due,setup,tuple(k for k,v in checks.items() if not v)


def thresholds():
    out={}
    for case,c in COSTS.items():
        out[case]={}
        for ticket,fresh in product((62,42),(False,True)):
            key=str(ticket)+('_new' if fresh else '_repeat')
            due,setup,bad=gate(ticket,c,fresh,START)
            out[case][key]=dict(debit=due,setup=setup,minimum=due*10,
                                reverse=receipts(ticket,c),failures_at_start=list(bad),
                                largest_stopping_micro=(85*due+100*c.fee)//(100*MICRO))
    return out


def choose(tapes,d):
    by_rule=dict.fromkeys(RULES,None)
    for name in NAMES:
        bars=tapes[name]
        last=bars.get(d-H)
        context=[bars.get(d-i*H) for i in range(2,26)]
        if not last or None in context:
            continue
        floor=min(b.low for b in context)
        ceiling=max(b.high for b in context)
        if not by_rule['recovery'] and last.low<floor<last.close<=ceiling:
            by_rule['recovery']=name
        if not by_rule['continuation'] and ceiling<last.close:
            by_rule['continuation']=name
    return by_rule


def calendar(tapes,start,end):
    return {d:choose(tapes,d) for d in range(start,end,CLOCK)}


def settle(tape,trade,c):
    """Only inspect observations after a purchase, stopping at first missing or due bar."""
    entry,ticket=trade['entry'],trade['ticket']
    trigger=None
    for t in range(entry,entry+LIFE+H,H):
        bar=tape.get(t)
        due=trigger is not None or t==entry+LIFE
        if bar is None:
            trade.update(reason='exit_missing' if due else 'held_missing',missing_at=t)
            return t
        if due:
            x=bar.open if trigger is None else min(bar.open,trigger)
            received=receipts(ticket,c,trade['entry_price'],x)
            trade.update(exit=t,exit_price=x,gross=received,net=received-c.fee-trade['debit'],
                         duration=(t-entry)//H,reason='time' if trigger is None else 'stop',
                         trigger_low=trigger,next_open=bar.open)
            return t
        if 100*(receipts(ticket,c,trade['entry_price'],bar.low)-c.fee)<=85*trade['debit']:
            trigger=bar.low
    raise ValueError('unclosed trade')


def size_counts():
    return zero('tested passed blocked missing_fill bought sold wins stops duration_hours')


def account(tapes,signals,end,c,rule,policy):
    require(rule in RULES and policy in POLICIES,'choice')
    levels={k:size_counts() for k in ('62','42')}
    failures={k:zero('cap available equity reverse mark') for k in levels}
    observed=zero('frozen occupied late quiet selected')
    events=dict.fromkeys('first_attempt first_42 first_return first_same first_cross after_cross'.split())
    events.update(crossings=0,later_62=0,transitions_to_62=0)
    cash=START
    setup=set()
    busy=-1
    previous=-1
    unresolved=False
    first_name=None
    first_retry=None
    first_blocked_42=None
    trades=[]
    repeat=10*(62*CENT+c.fee)
    eligible_fallback=0
    for d,options in signals.items():
        require(previous<d and d%CLOCK==0,'chronology')
        previous=d
        if d<=busy:
            observed['occupied']+=1
            continue
        if unresolved:
            observed['frozen']+=1
            continue
        if d+H+LIFE>=end:
            observed['late']+=1
            continue
        name=options[rule]
        if name is None:
            observed['quiet']+=1
            continue
        observed['selected']+=1
        fresh=name not in setup
        for ticket in (62,42):
            due,dep,bad=gate(ticket,c,fresh,cash)
            counts=levels[str(ticket)]
            counts['tested']+=1
            if ticket==42 and events['first_attempt'] is None:
                events['first_attempt']=d
                first_retry=dict(decision=d,symbol=name,cash=cash,minimum_62=10*(due+20*CENT),
                                 minimum_42=10*due,fresh=fresh)
            if bad:
                counts['blocked']+=1
                for reason in bad:
                    failures[str(ticket)][reason]+=1
                if ticket==62 and bad==('equity',):
                    eligible_fallback+=1
                    if policy=='fallback':
                        continue
                if ticket==42 and first_blocked_42 is None:
                    first_blocked_42=dict(decision=d,symbol=name,cash=cash,minimum=10*due,failed=list(bad))
                break
            counts['passed']+=1
            bar=tapes[name].get(d+H)
            if bar is None:
                counts['missing_fill']+=1
                break
            if ticket==42 and events['first_42'] is None:
                events['first_42']=d
                first_name=name
            if ticket==62 and events['first_42'] is not None:
                events['later_62']+=1
                events['transitions_to_62']+=trades[-1]['ticket']==42
                if events['first_return'] is None:
                    events['first_return']=d
                if name==first_name and events['first_same'] is None:
                    events['first_same']=d
                if events['first_cross'] is not None and events['after_cross'] is None:
                    events['after_cross']=d
            trade=dict(symbol=name,ticket=ticket,cash_before=cash,decision=d,entry=d+H,entry_price=bar.open,
                       deposit=dep,debit=due,exit=None,exit_price=None,gross=None,net=None,duration=None,reason=None)
            setup.add(name)
            trades.append(trade)
            counts['bought']+=1
            cash-=due
            require(cash>=0,'unfunded')
            busy=settle(tapes[name],trade,c)
            if trade['exit'] is None:
                unresolved=True
                break
            cash+=trade['gross']-c.fee
            require(cash==trade['cash_before']+trade['net'],'account settlement')
            counts['sold']+=1
            counts['wins']+=trade['net']>0
            counts['stops']+=trade['reason']=='stop'
            counts['duration_hours']+=trade['duration']
            if ticket==42 and trade['cash_before']<repeat<=cash:
                events['crossings']+=1
                if events['first_cross'] is None:
                    events['first_cross']=trade['exit']
            break
    amounts={k:sum(v[k] for v in levels.values()) for k in 'bought sold wins stops duration_hours'.split()}
    fees=(amounts['bought']+amounts['sold'])*c.fee
    deposits=len(setup)*c.deposit
    principal=sum(t['ticket']*CENT for t in trades)
    sales=sum(t['gross'] for t in trades if t['gross'] is not None)
    require(START+sales-principal-deposits-fees==cash and deposits==sum(t['deposit'] for t in trades),'cash')
    require(amounts['bought']==amounts['sold']+int(unresolved)==len(trades),'inventory')
    require(sum(observed.values())==len(signals) and observed['selected']==levels['62']['tested'],'clocks')
    require(levels['42']['tested']==(eligible_fallback if policy=='fallback' else 0),'retry')
    for bucket in levels.values():
        require(bucket['tested']==bucket['blocked']+bucket['passed']
                and bucket['passed']==bucket['bought']+bucket['missing_fill'],'funding')
    resolved=not unresolved
    return dict(**events,**amounts,status='unresolved' if unresolved else 'resolved',cash=cash,
                closing=cash if resolved else None,net=cash-START if resolved else None,fees=fees,
                deposits=deposits,principal=principal,sales=sales,enough_sales=amounts['sold']>=100,
                beats_cash=cash>START if resolved else None,decisions=observed,sizes=levels,
                first_retry=first_retry,first_blocked_42=first_blocked_42,
                eligible_fallback=eligible_fallback,failures=failures,trades=trades)


def baseline(fixed,archive):
    for k in ACCOUNT_KEYS:
        require(type(fixed[k]) is type(archive[k]) and fixed[k]==archive[k],'archived account '+k)
    require(fixed['sizes']['62']['tested']==archive['funding_gates']['tested'],'original tests')
    for k,v in archive['funding_gates'].items():
        require(fixed['sizes']['62'][k]==v,'archived gate '+k)
    for left,right in zip(fixed['trades'],archive['trades'],strict=True):
        for k in TRADE_KEYS:
            require(type(left[k]) is type(right[k]) and left[k]==right[k],'archived trade '+k)


def compare(fixed,alternate):
    split=alternate['first_42']
    for book in (fixed,alternate):
        require(book['sold']<=book['bought'],'sale count')
    if split is None:
        require(fixed['trades']==alternate['trades'],'no divergence')
    else:
        before=lambda b:[v for v in b['trades'] if v['decision']<split]
        require(before(fixed)==before(alternate),'shared prefix')
    delta=None if fixed['net'] is None or alternate['net'] is None else alternate['net']-fixed['net']
    return dict(additional_sales=alternate['sold']-fixed['sold'],
                additional_hours=alternate['duration_hours']-fixed['duration_hours'],
                additional_stops=alternate['stops']-fixed['stops'],change=delta,
                improved=None if delta is None else delta>0,restored=alternate['after_cross'] is not None,
                reached_100=alternate['enough_sales'],profitable=alternate['beats_cash'])


def evaluate(tapes,archive):
    paths={}
    pairs={}
    for window,(start,end) in WINDOWS.items():
        signals=calendar(tapes,start,end)
        for case,rule in product(COSTS,RULES):
            group=f'{window}/{case}/{rule}'
            source=archive['accounts'][group+'/all']
            fixed=account(tapes,signals,end,COSTS[case],rule,'fixed')
            baseline(fixed,source)
            alternate=account(tapes,signals,end,COSTS[case],rule,'fallback')
            paths[group+'/fixed']=fixed
            paths[group+'/fallback']=alternate
            pairs[group]=compare(fixed,alternate)
    require(len(paths)==48 and len(pairs)==24,'matrix')
    return dict(accounts=paths,pairs=pairs,thresholds=thresholds(),scale=USD,initial=START,
                improved_both=all(pairs[f'continuous/{k}/recovery']['improved'] is True
                                  for k in ('standard','stress')))
