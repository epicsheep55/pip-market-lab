"""Independent stateful chronology, sizing and one-step reset diagnostic."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from clock_check import *
from fractions import Fraction

CLOCK='42a74f079299385a476f8d7d2436d0ee67c121a18fd5161fa2b0c537ea29fe23'
POLICIES=('Monthly','Role11','Matched11')
SIZES=('Growth','Flat')

def requested(bal,mode):
    return 620_000 if mode=='Flat' else int(Fraction(31*bal,400*10_000))*10_000

def accepts(amount,money,fee):
    return amount>=420_000 and money>=10*(amount+2*fee) and money>=amount+2*fee

def choices(by_month,policy):
    return {m:(11 if policy=='Role11' else x['choices']['strict'] if policy=='Monthly'
               else 11 if x['choices']['strict'] else None) for m,x in sorted(by_month.items())}

def simulate(data,calendar,mode,case):
    bp,fee=TERMS[case]
    original=[]
    censored=[]
    for m,role in calendar.items():
        if not role:
            continue
        starts=[e for e in data[role] if month(e['decision'])==m]
        original.extend(starts)
        if any(e['kind']=='unpriced' and e['observed']<month_start(move(m,1)) for e in data[role]):
            censored.append(m)
    require([e['decision'] for e in original]==sorted(set(e['decision'] for e in original)))
    held=None
    paid=START
    peak=START
    draw=0
    events=[]
    skips=Counter()
    intrusions=[]
    reset={}
    turnover=Counter()
    flows={m:[] for m in calendar}
    after_halt=None
    def settle_lot(item):
        nonlocal peak,paid,draw
        returned=item['credit']
        paid+=returned
        peak=max(peak,paid)
        draw=max(draw,peak-paid)
        require(paid==item['pre']+item['net'])
        flows[month(item['exit'])].append(item['net'])
    for ev in original:
        t=ev['decision']
        m=month(t)
        require(ev['arm']==calendar[m])
        if held and held['kind']=='unpriced':
            skips['suppressed_after_unpriced_entry']+=1
            if t<=held['observed']:
                skips['still_pending_at_gap']+=1
            continue
        if held and t<=held['exit']:
            skips['busy']+=1
            intrusions.append([t,ev['arm'],held['role'],held['exit']])
            continue
        if held:
            settle_lot(held)
            held=None
        amount=requested(paid,mode)
        allowed=accepts(amount,paid,fee)
        if m not in reset:
            reset[m]=dict(first_free=t,settled=paid,request=amount,admitted=allowed,
                          wrong_reset_request=620_000,difference=amount-620_000)
        if not allowed:
            skips['funding']+=1
            continue
        if ev['kind']=='no_entry':
            skips['no_entry']+=1
            continue
        paid-=amount+2*fee
        seen=ev['observed']
        held=dict(role=ev['arm'],decision=t,entry=t+H,symbol=ev['symbol'],kind=ev['kind'],
                  pre=paid+amount+2*fee,request=amount,observed=seen)
        if ev['kind']=='unpriced':
            held.update(exit=None,credit=None,net=None)
            after_halt=dict(free_before_sale_reserve=paid+fee,after_sale_reserve=paid,
                            hour=seen,role=ev['arm'],ticket=amount)
        else:
            ratio=ev['ratio']
            net=archived_change(amount,ratio,case)
            held.update(exit=seen,credit=net+amount+2*fee,net=net)
            if m!=month(seen):
                turnover['held_across_month']+=1
                if not calendar[month(seen)]:
                    turnover['settled_during_cash']+=1
                elif calendar[month(seen)]!=ev['arm']:
                    turnover['settled_after_change']+=1
        events.append(held)
    if held and held['kind']!='unpriced':
        settle_lot(held)
    targets=[r['request'] for r in events]
    known=[r for r in events if r['net'] is not None]
    booked=sum(r['net'] for r in known)
    require(booked==sum(sum(z) for z in flows.values()))
    if after_halt:
        require(paid==START+booked-after_halt['ticket']-2*fee)
    else:
        require(paid==START+booked)
    require(len(original)==len(events)+sum(skips[k] for k in ('busy','no_entry','funding','suppressed_after_unpriced_entry')))
    # A role that stopped during a cash month leaves no source calendar when
    # requested later. Preserve known cash, but never treat omitted activity as $0.
    source_missing=censored[0] if censored and not after_halt else None
    if source_missing:
        require(not any(month(e['decision'])>source_missing for e in events),
                'unexpected purchase beyond an unavailable source')
    cash_months={m:(None if ((after_halt and m>=month(events[-1]['decision']))
                      or (source_missing and m>=source_missing)) else sum(vals))
                 for m,vals in flows.items()}
    return dict(roles=calendar,starts=len(original),sales=len(known),buys=len(events),
                min_ticket=min(targets,default=None),max_ticket=max(targets,default=None),
                net=None if after_halt or source_missing else booked,booked=booked,
                ending=None if after_halt or source_missing else paid,prefix_after_reserve=paid,
                source_missing=source_missing,draw=draw,missing=after_halt,censored=censored,
                skipped=dict(skips),intrusions=intrusions,
                months=cash_months,turnover=dict(turnover),reset=reset,holdings=events)

def run():
    proto,inventory,events=load(DESIGN)
    prior=json.loads(read(HERE/'Clock.json',CLOCK))
    require(prior['inventory']==inventory)
    summaries={}
    diagnostics={}
    for key,by_month in prior['months'].items():
        basket,phase=key.split('/')
        data={i:events[basket,phase,i] for i in ROLES}
        for policy in POLICIES:
            selected=choices(by_month,policy)
            for size in SIZES:
                for cost in TERMS:
                    account=simulate(data,selected,size,cost)
                    path='/'.join((key,policy,size,cost))
                    summaries[path]=account
                    monthly=[r for m,r in account['reset'].items() if m!=min(selected)]
                    diagnostics[path]=dict(
                        months_with_free_decision=len(monthly),wrong_size_after_reset=sum(r['difference']!=0 for r in monthly),
                        wrong_admission_after_reset=sum(not r['admitted'] for r in monthly),
                        equal_hour_overlap=sum(t==end for t,_,_,end in account['intrusions']),
                        repeated_asset_trade=sum(a['symbol']==b['symbol'] for a,b in zip(account['holdings'],account['holdings'][1:])))
    out=dict(clock=CLOCK,method=fingerprint(HERE/'availability.py'),
             diagnostics=diagnostics,accounts=summaries)
    return out

if __name__=='__main__':
    x=run()
    print(write('Availability.json',x))
    for k,a in x['accounts'].items():
        if '/Monthly/Growth/' in k or k.endswith('/Role11/Growth/standard'):
            print(k,{f:v for f,v in a.items() if f not in ('roles','reset','holdings','months')},x['diagnostics'][k])
