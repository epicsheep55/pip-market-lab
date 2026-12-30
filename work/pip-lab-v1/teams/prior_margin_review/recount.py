"""Compute the fixed-calendar diagnostic only after verifying the sealed coverage."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import coverage as c

COVERAGE='e9aa23b0a3663f8c48a55f34e5dab3ef84277d8451b49e3c5cbaf2ef89512d76'
MASKS='e57fd196095a0ef98f86c8fc6665bf9508bb87d14e0f0ffafa690c91628f4838'
require=c.require


def fits(balance,principal,fee):
    return 420000<=principal<=620000 and principal%10000==0 and (
        principal+fee*2<=820000 and (principal+fee*2)*10<=balance)


def check_original(row):
    cost=row['scenario']
    fee=row['fee']
    require((row['bps'],fee)=={'standard':(20,3100),'stress':(50,6200)}[cost],'cost scenario')
    cash=c.BALANCE
    for item in row['trades']:
        size,pnl,after=item[5],item[7],item[8]
        require(type(after) is int and type(pnl) is int and type(size) is int,'original types')
        require(fits(cash,size,fee),'original cap')
        require(size==min(620000,(min(820000,cash//10)-2*fee)//10000*10000),'original sizing')
        cash+=pnl
        require(cash==after,'settled cash')
    original=cash-c.BALANCE
    require(len(row['trades'])==row['n'] and original==row['closed_net'],'original sum')
    require(row['net']==(None if row['unresolved'] else original),'original unresolved')
    require(row['hold_sol'] is None or type(row['hold_sol']) is int,'benchmark')
    if row['unresolved'] is not None:
        require(fits(cash,row['unresolved']['size'],fee),'original missing ticket')
    # Exercise the timing checks for the separate high-cost books as well.
    for _ in c.events(row):
        pass


def booked(sequence,fee):
    balance=c.BALANCE
    best=0
    feasible=True
    for t in sequence:
        require(type(t[7]) is int,'missing closed amount')
        if not fits(balance,t[5],fee):
            feasible=False
        balance+=t[7]
        best=max(best,t[7])
    return balance-c.BALANCE,best,feasible


def score(row,stress,mask,coverage):
    # Each argument is already restricted to exactly the same basket, rule and period.
    require(all(row[k]==stress[k] for k in ('id','group','phase','start','end')),'stress context')
    check_original(row)
    check_original(stress)
    retained=[r for d,r in zip(mask,row['trades'],strict=True) if d=='admit']
    require(len(retained)==coverage['retained'],'admission count')
    amount,best,feasible=booked(retained,row['fee'])
    if coverage['unresolved_decision']=='admit':
        feasible = feasible and fits(c.BALANCE+amount,row['unresolved']['size'],row['fee'])
    final=amount if feasible and row['unresolved'] is None else None
    # The first six fields are decision, symbol, entry, exit, reason and stake.
    high={tuple(r[:6]):r for r in stress['trades']}
    require(len(high)==len(stress['trades']),'duplicate stress identity')
    matched=[high[tuple(r[:6])] for r in retained if tuple(r[:6]) in high]
    stress_sum,_,stress_affordable=booked(matched,stress['fee'])
    unmatched=len(retained)-len(matched)
    if unmatched:
        stress_affordable=None
    stress_net=stress_sum if final is not None and stress_affordable else None
    without=final-best if final is not None else None
    original,sol=row['net'],row['hold_sol']
    beats=lambda reference: None if final is None or reference is None else final>reference
    comparison=dict(cash=beats(0),original=beats(original),sol=beats(sol))
    positive_stress=None if stress_net is None else stress_net>0
    positive_without=None if without is None else without>0
    basic=all(x is True for x in (*comparison.values(),positive_stress,positive_without))
    return dict(**coverage,affordable=feasible,retained_booked_net=amount,
                net=final,best_positive=best if final is not None else None,
                without_best=without,original=original,hold_sol=sol,cash_control=0,
                improvement=final-original if final is not None else None,
                beats=comparison,stress_matched=len(matched),stress_unmatched=unmatched,
                stress_affordable=stress_affordable,stress=stress_net,original_stress=stress['net'],
                stress_hold_sol=stress['hold_sol'],positive_stress=positive_stress,
                positive_without_best=positive_without,
                meets_window_conditions=basic and (row['phase']!='later' or len(retained)>=100))


def summarize(records):
    known=[p for p in records if p['net'] is not None]
    active=[p for p in known if p['retained']>0]
    return dict(paths=len(records),completed=len(known),unresolved=sum(x['unresolved'] for x in records),
        infeasible=sum(not x['affordable'] for x in records),active=len(active),
        inactive=len(known)-len(active), completed_sales=sum(x['original_sales'] for x in known),
        retained_sales=sum(x['retained'] for x in known),
        retained_100=sum(x['retained_100'] for x in known),
        improved_including_idle=sum(x['beats']['original'] for x in known),
        improved_active=sum(x['beats']['original'] for x in active),
        above_cash=sum(x['beats']['cash'] for x in known),
        above_all_controls=sum(all(v is True for v in x['beats'].values()) for x in known),
        still_positive_without_best=sum(x['positive_without_best'] is True for x in known),
        positive_stress=sum(x['positive_stress'] is True for x in known),
        stress_unmatched=sum(x['stress_unmatched'] for x in records),
        costs_and_concentration=sum(all(v is True for v in
            (*x['beats'].values(),x['positive_without_best'],x['positive_stress'])) for x in active),
        meets_window_conditions=sum(x['meets_window_conditions'] for x in records))


def verify():
    cov=c.read(c.HERE/'Coverage.json',COVERAGE)
    masks=c.read(c.HERE/'Decisions.json',MASKS)
    ledgers=c.load()
    require(c.coverage(ledgers)==(cov,masks),'frozen eligibility changed')
    require(any(p['mixed_completed']>0 for p in cov['summary'].values()),'coverage stop')
    paths={}
    eligibility={}
    for label,counts in cov['paths'].items():
        basket,rule,phase=label.split('/')
        key=(basket,int(rule),phase)
        paths[label]=score(ledgers[key+('standard',)],ledgers[key+('stress',)],masks[label],counts)
    for basket in c.DATES:
        for rule in range(1,13):
            label=f'{basket}/{rule:02d}'
            eligibility[label]=all(paths[label+'/'+p]['meets_window_conditions'] for p in c.PHASES[1:])
    summary={phase:summarize([r for k,r in paths.items() if k.endswith('/'+phase)]) for phase in c.PHASES[1:]}
    return dict(unit='USD millionths',plan=c.PLAN,receipt=c.RECEIPT,coverage=COVERAGE,
                masks=MASKS,calculation=c.digest(Path(__file__)),paths=paths,eligible=eligibility,summary=summary)


if __name__=='__main__':
    c.environment()
    totals=verify()
    print(c.emit('Totals.json',totals))
    print(totals['summary'])
