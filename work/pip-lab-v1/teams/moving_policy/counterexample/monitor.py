"""Cross-check every cash flow with a separate sequential calculation."""
from ledger import *

def mirror(policy,case,rate,events):
    # Event deadlines are fixed. There is no alternate trading rule if a loss blocks funding.
    cost,fee=FEES[rate]
    amounts,marks=[],[]
    running=policy.initial
    failed=None
    before=0
    for event in events:
        now=event['decision']
        must(now>before)
        base=policy.fixed if case=='flat' else (31*running//4_000_000)*CENT
        need=base+fee+fee
        within=need*10<=running and need<=running and (case!='flat' or policy.flat_limit is None or need<=policy.flat_limit)
        if base<LOW or not within:
            failed=now
            break
        r=event['ratio']
        # Independent operation order for settled cash, preserving the contract's ratio floor.
        numerator,denominator=r.as_integer_ratio()
        proceeds=int((base*((1_000_000-cost)/1_000_000)**2)*r)
        full=math.floor(base*r)
        final=running+proceeds-need
        row=[now,event['symbol'],event['entry'],event['observed'],event['kind'],r.hex(),
             running,base,base+fee,proceeds-fee,full-base,final-running,final]
        amounts.append(row)
        exact_proceeds=(base*(MICRO-cost)**2*numerator)//(denominator*MICRO**2)
        exact_gross=base*numerator//denominator
        delta=proceeds-exact_proceeds
        gross_delta=full-exact_gross
        must(abs(delta)<=1 and abs(gross_delta)<=1,'precision cliff')
        marks.append(dict(decision=now,principal=base,settled=running,tenth_headroom=running//10-need,
           cash_headroom=running-need,all_in=need,net_rounding=delta,gross_rounding=gross_delta))
        running=final
        before=event['observed']
    return amounts,failed,marks

def compare_cashflow(policy,case,rate,events,book):
    check,halt,marks=mirror(policy,case,rate,events)
    must(check==[trade_vector(p) for p in book['positions']] and halt==book['block'],'direct replay')
    for x,y in zip(marks,book['funding']):
        must(x['decision']==y['decision'] and x['cash_headroom']==y['cash_after_reserve']
             and x['tenth_headroom']==y['tenth_after_reserve'] and x['principal']==y['stake'],'fee reserve')
    if marks:
        extreme=max(marks,key=lambda r:r['all_in']/r['settled'])
        largest=dict(decision=extreme['decision'],all_in=extreme['all_in'],settled=extreme['settled'])
    else:
        largest=None
    return dict(matches=len(check),first_block=halt,highest_fraction=largest,
          smallest_cash_slack=min((x['cash_headroom'] for x in marks),default=None),
          smallest_10pct_slack=min((x['tenth_headroom'] for x in marks),default=None),
          sale_floor_differences=sum(bool(x['net_rounding']) for x in marks),
          gross_floor_differences=sum(bool(x['gross_rounding']) for x in marks),
          absolute_roundoff=sum(abs(x['net_rounding']) for x in marks))

def change_later_prices(policy,case,rate,labels,choices,events,before):
    # A causality diagnostic only. Hide actual outcomes from the cutoff onward.
    out=[]
    for cut_label in labels:
        cutoff=stamp(cut_label)
        if before['block'] is not None and before['block']<cutoff:
            continue
        changed=[e if e['observed']<cutoff else dict(e,ratio=.85 if e['kind']=='stop' else 1.) for e in events]
        after=run(policy,case,rate,labels,choices,changed)
        def signature(book):
            return dict(sold=[trade_vector(p) for p in book['positions'] if p['observed']<cutoff],
                monthly=[o for o in book['months'] if o['month']<cut_label],
                decisions=[o for o in book['reviews'] if o['decision']<=cutoff],
                funding=[o for o in book['funding'] if o['decision']<=cutoff])
        left=signature(before)
        must(left==signature(after),'future settlement leakage at '+cut_label)
        out.append(dict(month=cut_label,replaced=sum(a['ratio']!=b['ratio'] for a,b in zip(events,changed)),
                 preserved_reviews=len(left['decisions']),preserved_admissions=len(left['funding']),
                 preserved_settlements=len(left['sold']),digest=fingerprint(left)))
    return out

def verify_nominal(src):
    checks=[]
    for phase in ORDER:
        labels=tuple(m for m in MONTHS if stage(m)==phase)
        expected=src['expected'][phase]
        events=[e for e in src['accepted'] if e['phase']==phase]
        for case,size in SIZING.items():
            for rate,cost in COST_MAP.items():
                trial=run(NATIVE,case,rate,labels,src['choices'],events)
                must(trial['block'] is None)
                risks=compare_cashflow(NATIVE,case,rate,events,trial)
                control=sol(src['controls'],phase,phase,NATIVE,rate)
                ref=expected['sol',rate]
                for target,key in (('entry','entry'),('exit','exit'),('entry_price','entry_price'),
                     ('exit_price','exit_price'),('symbol','symbol'),('stake','stake'),('net','sol_net'),
                     ('gross','sol_gross'),('ending','sol_final'),('charges','sol_costs')):
                    must(control[target]==ref[key],'old SOL '+target)
                for bucket,key in (('Reviews','reviews'),('Positions','positions')):
                    saved=expected[bucket,size,cost]
                    for actual,reference in zip(trial[key],saved,strict=True):
                        check_row(reference,actual,phase+' '+key)
                for m,extra,ref in zip(trial['months'],trial['extras'],expected['Months',size,cost],strict=True):
                    left,right=stamp(m['month']),stamp(following(m['month']))
                    exposure=sum(max(0,min(p['observed']+H,right)-max(p['entry'],left))//H for p in trial['positions'])
                    combo=dict(month=m['month'],role=extra['role'],opening_settled=m['opening'],purchases=m['buys'],
                        sales=m['n'],known_net=m['net'],net=m['net'],ending_settled=m['end'],available=m['cash_end'],
                        debits=m['debits'],receipts=m['credits'],open_at_end=extra['carry_out'],
                        carried_role=extra['carried_role'],from_prior_month=extra['from_prior_month'],
                        exposed_hours=exposure,blocked=0,status='gain' if m['net']>0 else 'loss' if m['net']<0 else 'flat')
                    check_row(ref,combo,'monthly')
                actual=metrics(trial,NATIVE,rate)
                ref=expected['Account',size,cost]
                must(trial['booked']==ref['net'] and ref['final']==OLD+trial['booked'] and ref['complete'])
                must(actual['fixed']+actual['proportional']==ref['fees'])
                for local,remote in (('n','sales'),('wins','wins'),('stops','stop_sales'),('gross','gross'),
                       ('draw','drawdown'),('minimum','stake_min'),('maximum','stake_max'),
                       ('debits','paid'),('credits','closed_credits')):
                    must(actual[local]==ref[remote],'archived account '+local)
                concentration=reductions(trial)
                for local,remote in (('retained_others_after_sale','without_best'),
                         ('retained_others_after_asset','without_asset'),('retained_others_after_month','without_month')):
                    must(concentration[local]==ref[remote],'archived concentration')
                changed=change_later_prices(NATIVE,case,rate,labels,src['choices'],events,trial)
                checks.append(dict(phase=phase,size=case,charges=rate,nominal_start=NATIVE.initial,
                     net=trial['booked'],sales=actual['n'],reviews=len(trial['reviews']),months=len(trial['months']),
                     controls=1,matched=True,risk=risks,causality=changed))
    must(len(checks)==18)
    return checks
