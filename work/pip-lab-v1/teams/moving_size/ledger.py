"""PIP-205. One position, settled-equity sizing, no refills. All cash in integer microdollars."""
from math import floor, isfinite
from sources import MONTHS, ENDPOINTS, month, check

UNIT=1_000_000
CENT=10_000
START=40_000*UNIT
FLAT=3_100*UNIT
CEILING=4_100*UNIT
RATES={'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}
TRADE_COLUMNS=['decision','symbol','entry','sale','reason','ratio_hex','opening','principal','debit','credit','gross','net','end']
MONTH_COLUMNS=['month','opening','buys','n','net','end','debits','credits','cash_end','open_cost']
SUMMARY_COLUMNS=['n','wins','stops','gross','fixed','proportional','debits','credits','draw','minimum','maximum',
                 'first_block','net','end','sol','best','best_decision','no_best_net','no_best_n','no_best_block',
                 'four','ten','negative','positive']


def ticket(equity,case,fee):
    check(type(equity) is int and equity>=0 and case in ('flat','moving') and type(fee) is int and fee>=0)
    if case=='moving':
        # 7.75% = 31/400. Round down *once*, on the resulting principal in cents.
        size=(31*equity//(400*CENT))*CENT
        room=equity//10
        check(400*size<=31*equity<400*(size+CENT) and room<=41*equity//400)
    else:
        size=FLAT
        room=min(equity//10,CEILING)
    if not size or size+2*fee>room:
        return None
    return size


def amounts(principal,ratio,q,f):
    check(type(principal) is int and principal>0 and isfinite(ratio) and ratio>0 and 0<=q<UNIT and f>=0)
    gross=floor(principal*ratio)-principal
    credit=floor(principal*((UNIT-q)/UNIT)**2*ratio)-f
    debit=principal+f
    change=credit-debit
    check(gross>=change+2*f)
    return debit,credit,gross,change


def replay(events,case,rate,skip=None):
    q,f=RATES[rate]
    prior,settled=None,START
    output=[]
    for order in events:
        decision,name,buy,sale,reason,ratio_hex=order
        check(buy<=sale and decision<buy and (prior is None or prior<decision),'non-overlap')
        prior=sale
        if decision==skip:
            continue
        p=ticket(settled,case,f)
        if p is None:
            return output,decision
        debit,credit,gross,change=amounts(p,float.fromhex(ratio_hex),q,f)
        check(debit+f<=settled//10 and debit+f<=settled)
        end=settled-debit+credit
        check(end==settled+change and end>=0)
        output.append([*order,settled,p,debit,credit,gross,change,end])
        settled=end
    return output,None


def periods(positions,blocked):
    months=[]
    cash=equity=START
    for label in MONTHS:
        if blocked is not None and month(blocked)<=label:
            break
        bought=[t for t in positions if month(t[2])==label]
        sold=[t for t in positions if month(t[3])==label]
        held=[t for t in positions if month(t[2])<=label<month(t[3])]
        check(len(held)<=1)
        change=sum(t[11] for t in sold)
        debit=sum(t[8] for t in bought)
        credit=sum(t[9] for t in sold)
        carry=sum(t[8] for t in held)
        cash+=credit-debit
        end=equity+change
        check(end==cash+carry and cash>=0,'month carry')
        months.append(dict(month=label,opening=equity,buys=len(bought),n=len(sold),net=change,
                           end=end,debits=debit,credits=credit,cash_end=cash,open_cost=carry))
        equity=end
    if blocked is None:
        check(cash==equity==START+sum(t[11] for t in positions))
    return months


def peak_drop(rows):
    peak=START
    loss=0
    peak_time=None
    marks=None
    for t in rows:
        value=t[12]
        if value>peak:
            peak,peak_time=value,t[3]
        if peak-value>loss:
            loss=peak-value
            marks=dict(peak=peak,when_high=peak_time,low=value,when_low=t[3])
    return loss,marks


def checkpoint(events,positions,months,blocked,case,rate,cut,sol_ratio):
    q,f=RATES[rate]
    left=[r for r in events if r[0]<cut]
    rows=[r for r in positions if r[0]<cut]
    check(all(t[3]<cut for t in left) and all(t[3]<cut for t in rows))
    monthly=[m for m in months if m['month']<month(cut)]
    fail=blocked if blocked is not None and blocked<cut else None
    draw,span=peak_drop(rows)
    expected=sum(t[11] for t in rows)
    gross=sum(t[10] for t in rows)
    fixed=len(rows)*2*f
    sizes=[t[7] for t in rows]
    passive=amounts(FLAT,float.fromhex(sol_ratio),q,f)[3]
    check(ticket(START,'moving',f)==ticket(START,'flat',f)==FLAT)
    summary=dict(n=len(rows),wins=sum(t[11]>0 for t in rows),stops=sum(t[4]=='stop' for t in rows),
                 gross=gross,fixed=fixed,proportional=gross-expected-fixed,
                 debits=sum(t[8] for t in rows),credits=sum(t[9] for t in rows),draw=draw,
                 minimum=min(sizes,default=None),maximum=max(sizes,default=None),first_block=fail)
    check(summary['credits']-summary['debits']==expected)
    details=dict(peak_to_low=span,over_flat=sum(p>FLAT for p in sizes),
                 over_old_all_in=sum(p+2*f>CEILING for p in sizes),equal_flat=sizes.count(FLAT),
                 first=sizes[0] if sizes else None,last=sizes[-1] if sizes else None,
                 smaller=sum(p<FLAT for p in sizes),spent_principal=sum(sizes),
                 funded_net=expected,cash_end=START+expected,sol_end=START+passive)
    if fail is not None:
        summary.update({k:None for k in SUMMARY_COLUMNS if k not in summary})
        summary['sol']=passive
        return summary,details
    check(len(rows)==len(left))
    check(sum(m['n'] for m in monthly)==len(rows) and sum(m['net'] for m in monthly)==expected)
    check(monthly[-1]['end']==monthly[-1]['cash_end']==START+expected)
    winner=max((t for t in rows if t[11]>0),key=lambda t:t[11],default=None)
    when=winner[0] if winner else None
    gain=winner[11] if winner else 0
    alternative,alt_fail=replay(left,case,rate,skip=when)
    no_best=sum(t[11] for t in alternative) if alt_fail is None else None
    if alt_fail is None:
        check(len(alternative)==len(rows)-int(winner is not None))
        if case=='flat' or winner is None:
            check(no_best==expected-gain,'constant-size removal')
    summary.update(net=expected,end=START+expected,sol=passive,best=gain,best_decision=when,
                   no_best_net=no_best,no_best_n=len(alternative),no_best_block=alt_fail,
                   four=sum(m['net']>=4_000*UNIT for m in monthly),ten=sum(m['net']>=10_000*UNIT for m in monthly),
                   negative=sum(m['net']<0 for m in monthly),positive=sum(m['net']>0 for m in monthly))
    original={t[0]:t for t in rows}
    changed=sum(t[7]!=original[t[0]][7] for t in alternative)
    details.update(best_name=winner[1] if winner else None,best_sale=winner[3] if winner else None,
                   no_best_resized=changed,no_best_draw=peak_drop(alternative)[0],
                   funded_no_best=sum(t[11] for t in alternative),
                   net_48k=expected>=48_000*UNIT,balance_48k=START+expected>=48_000*UNIT,
                   cash=expected>0,beats_sol=expected>passive,hundred=len(rows)>=100,
                   no_best_positive=no_best is not None and no_best>0,all_four=summary['four']==len(monthly),
                   name_net={name:sum(t[11] for t in rows if t[1]==name) for name in sorted({t[1] for t in rows})})
    check(list(summary)==SUMMARY_COLUMNS)
    return summary,details


def account(events,case,rate,controls):
    rows,blocked=replay(events,case,rate)
    monthly=periods(rows,blocked)
    result=dict(trades=rows,monthly=monthly)
    details={}
    for horizon,cut in ENDPOINTS.items():
        a,b=checkpoint(events,rows,monthly,blocked,case,rate,cut,controls[horizon]['ratio_hex'])
        result[horizon],details[horizon]=a,b
    if blocked is None:
        y,t=result['year'],result['full']
        extra=t['net']-y['net']
        check(sum(m['net'] for m in monthly[12:])==extra==t['end']-y['end'])
        tail=rows[y['n']:]
        if tail:
            check(tail[0][6]==y['end'])
        details['extension']=dict(first=tail[0][7] if tail else None,n=len(tail),opening=y['end'],end=t['end'],
                                  net=extra,matched_hold_change=t['sol']-y['sol'],
                                  four=t['four']-y['four'],ten=t['ten']-y['ten'])
    else:
        details['extension']=None
    return result,details


def experiment(events,controls):
    results,extra={},{}
    for mode in ('moving','flat'):
        for rate in RATES:
            key=mode+'|'+rate
            results[key],extra[key]=account(events,mode,rate,controls)
    contrasts={}
    for rate in RATES:
        left=results['moving|'+rate]
        right=results['flat|'+rate]
        gaps={}
        for end in ENDPOINTS:
            a,b=left[end]['net'],right[end]['net']
            gaps[end]=a-b if None not in (a,b) else None
        gaps['extension']=gaps['full']-gaps['year'] if None not in gaps.values() else None
        gaps['improvement']=all(v is not None and v>0 for v in gaps.values())
        contrasts[rate]=gaps
    return results,dict(accounts=extra,moving_minus_flat=contrasts,
                        repeatable=all(contrasts[r]['improvement'] for r in ('standard','higher')))
