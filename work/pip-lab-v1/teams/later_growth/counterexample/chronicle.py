"""Independent source timing and cutoff accounting. All timestamps are UTC seconds."""
from source import *

from features import signal

def debit_credit(stake,ratio,case):
    bps,fee=TERMS[case]
    credit=int(stake*((10000-bps)/10000)**2*ratio)
    gross=int(stake*ratio)-stake
    return credit,gross,credit-stake-2*fee

def evaluate(position,bar,t):
    d,s,a,end,stake=position[:5]
    need(t>=a and t<=end)
    if not bar or bar[0]<=0:
        return ('no_entry' if t==a else 'unpriced'),None
    if t==a:
        position.append(bar[0])
    x=bar[0]/position[5]
    if t==end:
        return 'time',x
    if bar[2]<=.85*position[5]:
        return 'stop',min(.85,x)
    return None

def stream(tape,mood,left,right,until=None,choose_signal=signal):
    # Decision phase uses only completed bars. The current bar is applied afterwards.
    stop=until or right
    need(left<=stop<=right)
    funds=dict.fromkeys(ROLES,START)
    pending={}
    disabled=set()
    saves={i:[] for i in ROLES}
    counts={i:Counter() for i in ROLES}
    decisions={}
    starts=[]
    for t in range(left,stop,H):
        if t%(6*H)==0:
            decisions[t]=choose_signal(tape,mood,t)
            for i,s in decisions[t].items():
                if i in disabled:
                    continue
                c=counts[i]
                c['reviews']+=1
                if s is None:
                    continue
                c['signals']+=1
                if i in pending:
                    c['overlap']+=1
                    continue
                end=t+H*(1+HOLD[i-1])
                if end>=right:
                    c['window_end']+=1
                    continue
                cap=min(funds[i]//10,820000)-6200
                stake=min(620000,cap//10000*10000)
                if stake<420000:
                    c['too_small']+=1
                    continue
                starts.append((t,i,s,stake))
                pending[i]=[t,s,t+H,end,stake]
        for i in list(pending):
            p=pending[i]
            d,s,a,end,stake=p[:5]
            if t<a:
                continue
            result=evaluate(p,tape[s].get(t),t)
            if result is None:
                continue
            kind,ratio=result
            counts[i][kind]+=1
            net=None
            if ratio is not None:
                net=debit_credit(stake,ratio,'standard')[-1]
                funds[i]+=net
            if kind=='unpriced':
                disabled.add(i)
            saves[i].append(dict(decision=d,symbol=s,entry=a,observed=t,kind=kind,
                                 ratio=ratio,native=stake,net=net))
            del pending[i]
    if until is None:
        need(not pending,'pending at final close')
    for c in counts.values():
        c['no_signal']=c['reviews']-c['signals']
        c['unreviewed']=len(range(left,stop,6*H))-c['reviews']
    return saves,counts,decisions,starts

def archived(arms,phase):
    calls={i:[] for i in ROLES}
    for i in ROLES:
        raw=arms[i][phase]
        need(raw['unresolved'] is None and raw['n']==sum(raw['audit'].get(k,0) for k in ['time','stop']))
        for t,s,a,b,k,stake,r,net,_ in raw['trades']:
            calls[i].append(dict(decision=t,symbol=s,entry=a,observed=b,kind=k,native=stake,ratio=r,net=net))
    return calls

def original_check(streamed,arms,phase):
    events,counts,signals,starts=streamed
    sales=0
    for i in ROLES:
        ref=arms[i][phase]
        need({k:v for k,v in counts[i].items() if k not in ['no_signal','unreviewed']}==ref['audit'],'audit')
        bal=START
        for e,x in zip(events[i],ref['trades'],strict=True):
            bal+=e['net']
            y=[e[k] for k in ['decision','symbol','entry','observed','kind','native']]
            need(y+[round(e['ratio'],12),e['net'],bal]==x,'native history')
            sales+=1
        need(ref['net']==bal-START)
    return sales

def tally(events,cut):
    # Pending depends only on whether a decision has been seen and settled by cutoff.
    first=ts(shift(month(cut),-1))
    prior=[e for e in events if e['decision']<cut]
    known=[e for e in prior if e['observed']<cut-H]
    gap=next((e['observed'] for e in known if e['kind']=='unpriced'),None)
    dated=[e for e in known if e['observed']>=first]
    sold=[e for e in dated if e['kind'] in ('time','stop')]
    net=sum(e['net'] for e in sold)
    status='missing' if gap is not None else 'idle' if not sold else 'positive' if net>0 else 'nonpositive'
    return dict(status=status,score=net if gap is None else None,known_net=net,closed=len(sold),
                pending=len(prior)-len(known),boundary=sum(e['observed']==cut-H for e in prior),
                earlier_opens=sum(e['decision']<first for e in sold),
                no_entry=sum(e['kind']=='no_entry' for e in dated),gap=gap,
                latest_known=max((e['observed']+H for e in sold),default=None))

def rank(events,t):
    by_role={i:tally(events[i],t) for i in ROLES}
    best=0
    high=0
    for i in ROLES:
        score=by_role[i]['score']
        if score is not None and score>high:
            best,high=i,score
    return best,by_role

def months(left,right):
    return list(dict.fromkeys(month(t) for t in range(left,right,DAY)))

def choose(old,new,left,right,phase):
    choices,scores,contrasts={},[],{}
    stale=rank(old,ts(shift(month(left),-1)))[0]
    first_phase={'validation':'explore','later':'validation','extension':'later'}[phase]
    for label in months(left,right):
        cut=ts(label)
        source=old if cut==left else new
        chosen,ranks=rank(source,cut)
        choices[label]=chosen
        nxt=ts(shift(label,1))
        future=rank(new,nxt)[0]
        for i,row in ranks.items():
            scores.append(dict(group='majors',phase=phase,month=label,
                source_phase=first_phase if cut==left else phase,prior_month=shift(label,-1),
                role=i,chosen=int(chosen==i),**row))
        def slots(i):
            return sum(cut<=e['decision']<nxt for e in new.get(i,()))
        contrasts[label]=dict(chosen=chosen,stale=stale,invalid_current=future,
                chosen_available=slots(chosen),stale_available=slots(stale),current_available=slots(future),
                dropped=sum(r['boundary'] for r in ranks.values()),
                pending=sum(r['pending'] for r in ranks.values()),
                opened_earlier=sum(r['earlier_opens'] for r in ranks.values()),
                eligible_sales=sum(r['closed'] for r in ranks.values()),
                known_positive=sum(r['status']=='positive' for r in ranks.values()))
        stale=chosen
    return choices,scores,contrasts

def perturb(old,base,tape,mood,left,right,phase):
    # Future bars are replaced, including the current open. Previous sentiment alone remains.
    proof=[]
    base_events,_,base_signals,base_starts=base
    from accounts import run_account,opportunity_table
    def snapshots(schedule,choices,cut):
        table,gaps=opportunity_table(schedule)
        return [run_account(phase,choices,table,gaps,policy,size,cost,cut)
                for cost in TERMS for policy in POLICIES for size in SIZES]
    for label in months(left,right):
        cut=ts(label)
        scratch={s:{**tape[s],**{t:(1.,1.,1.,1.,2.,1.,1.) for t in range(cut,right,H)}} for s in SYMS}
        temp={k:v if k<cut else (v+50)%101 for k,v in mood.items()}
        replay=stream(scratch,temp,left,right,cut+H)
        events,_,signals,starts=replay
        need(signals=={k:v for k,v in base_signals.items() if k<=cut},'current or later bar signal leak')
        need(starts==[r for r in base_starts if r[0]<=cut],'opening uses later data')
        for i in ROLES:
            need([e for e in events[i] if e['observed']<cut]==[e for e in base_events[i] if e['observed']<cut])
        # At cutoff every still-pending order receives a censor stamp. No later value is supplied.
        for d,i,s,stake in starts:
            if not any(e['decision']==d for e in events[i]):
                events[i].append(dict(decision=d,symbol=s,entry=d+H,
                    observed=cut+H,kind='unpriced',net=None,ratio=None,native=stake))
        past_choices={}
        for label2 in months(left,cut+H):
            c=ts(label2)
            need(rank(old if c==left else events,c)==rank(old if c==left else base_events,c),'score leak')
            past_choices[label2]=rank(old if c==left else events,c)[0]
        before=snapshots(base_events,past_choices,cut)
        after=snapshots(events,past_choices,cut)
        need(before==after,'portfolio timing leak')
        proof.append(dict(cut=label,replaced_asset_hours=len(SYMS)*(right-cut)//H,
            decisions_through_cut=len(signals),starts_through_cut=len(starts),
            closed_before_cut=sum(e['observed']<cut for i in ROLES for e in events[i]),
            account_visits_through_cut=sum(len(a[0]) for a in before),
            account_purchases_strictly_before_cut=sum(sum(p['entry']<cut for p in a[1]) for a in before),
            snapshot_digest=digest(pack(before)),
            role_decisions_through_cut=len(signals)*len(ROLES),same=True))
    return proof
