"""PIP-185. Fixed-calendar comparison and terminal checks."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from fractions import Fraction
from math import floor
import archive as a

RATES={'standard':(20,3100),'stress':(50,6200)}


def change(ticket,ratio,rate):
    bp,fee=RATES[rate]
    return floor(ticket*((10000-bp)/10000)**2*ratio)-ticket-2*fee


def fits(ticket,cash,rate):
    return (420000<=ticket<=620000 and ticket%10000==0 and
            ticket+2*RATES[rate][1]<=min(cash//10,820000))


def show(m,s,t,h):
    opens,_,lows,_=m.bars[s]
    entry=m.index(t+a.H)
    end=entry+h
    mark=lambda k:m.start+k*a.H
    v=opens[entry]
    if v<=0:
        return 'canceled',mark(entry),None
    for k in range(entry,end):
        if opens[k]<=0:
            return 'unresolved',mark(k),None
        if lows[k]<=0.85*v:
            return 'stop',mark(k),min(0.85,opens[k]/v)
    if opens[end]<=0:
        return 'unresolved',mark(end),None
    return 'time',mark(end),opens[end]/v


def passive(m,left,right):
    sol,=(s for s in m.names if s[:-4]=='SOL')
    buy=m.opening(sol,left+a.H)
    sell=m.opening(sol,right-a.H)
    return change(620000,sell/buy,'standard') if min(buy,sell)>0 else None


def original(m,screen,record,left,right):
    trades=[]
    closed_iter=iter(record['trades'])
    cash=a.START
    for t,name,p,status,rise in screen['events']:
        why,when,ratio=show(m,name,t,a.HOURS[record['id']-1])
        a.must(left<=t<right and fits(p,cash,'standard'),'original affordability')
        if status=='closed':
            a.must(why in ('stop','time'),'missing original price')
            net=change(p,ratio,'standard')
            cash+=net
            old=next(closed_iter)
            a.must(old==[t,name,t+a.H,when,why,p,round(ratio,12),net,cash],'original booked result')
        else:
            a.must(status==why,'original missing type')
            if why=='unresolved':
                a.must(when==record['unresolved']['unknown'],'unpriced timestamp')
        trades.append((t,name,p,status,rise,why,when,ratio))
    a.must(next(closed_iter,None) is None and cash-a.START==record['closed_net'],'original ending cash')
    a.must((None if record['unresolved'] else cash-a.START)==record['net'],'original completeness')
    hold=passive(m,left,right)
    a.must(hold==record['hold_sol'],'original passive')
    return trades,hold


def matched(trades):
    buckets=defaultdict(lambda:[0,0,0,0])
    for t,name,p,status,rise,_,_,ratio in trades:
        if status!='closed':
            continue
        month=datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m')
        cell=buckets[month,name,p]
        amount=change(p,ratio,'standard')
        cell[0]+=1
        cell[2]+=amount
        if rise is True:
            cell[1]+=1
            cell[3]+=amount
    strata=[[*k,*buckets[k]] for k in sorted(buckets)]
    expectation=sum((Fraction(k*total,n) for n,k,total,_ in buckets.values()),Fraction(0))
    return dict(groups=len(buckets),mixed=sum(0<k<n for n,k,_,_ in buckets.values()),
                expected=[expectation.numerator,expectation.denominator],strata=strata)


def account(trades,rate,reference):
    cash=a.START
    rows=[]
    failed=reason=None
    previous=-1
    arithmetic=sum(change(t[2],t[7],rate) for t in trades if t[3]=='closed' and t[4] is True)
    for t,s,p,status,rise,why,when,ratio in trades:
        a.must(t>previous,'overlap')
        if rise is False:
            continue
        if rise is None:
            failed,reason=t,'history'
            break
        if not fits(p,cash,rate):
            failed,reason=t,'budget'
            break
        if status=='canceled':
            continue
        if status=='unresolved':
            failed,reason=t,'unresolved'
            break
        result=change(p,ratio,rate)
        cash+=result
        rows.append([t,s,p,when,why,result,cash])
        previous=when
    earned=cash-a.START
    net=earned if reason is None else None
    best=max((v[5] for v in rows),default=None)
    a.must(sum(q[5] for q in rows)==earned and (net is None or net==arithmetic),'filtered reconciliation')
    return dict(net=net,reason=reason,failed=failed,sales=len(rows),wins=sum(v[5]>0 for v in rows),
                stops=sum(v[4]=='stop' for v in rows),reference_sales=sum(v[1]==reference for v in rows),
                reference_net=sum(v[5] for v in rows if v[1]==reference),closed_net=earned,best=best,
                without_best=net-max(0,best) if net is not None and best is not None else None,
                arithmetic=arithmetic,ledger=rows)


def compare(m,record,screen):
    trades,hold=original(m,screen,record,*a.window(record['group'],record['phase']))
    state=matched(trades)
    state.update(original=record['net'],sol=hold)
    for rate in RATES:
        state[rate]=account(trades,rate,a.REF[m.g])
    a.must(sum(v[3] for v in state['strata'])==screen['closed'] and
           sum(v[4] for v in state['strata'])==screen['rise_closed'] and
           sum(v[6] for v in state['strata'])==state['standard']['arithmetic'],'strata coverage')
    return state


def reason_summary(path,screen):
    amount=path['standard']['net']
    stronger=lambda x:amount is not None and x is not None and amount>x
    valid=dict(all_prices=(screen['unresolved']==0 and screen['canceled']==0),
               reference_complete=(not screen['days_missing'] and not screen['unknown']),
               mixed_control=path['mixed']>0,settled=amount is not None,cash=stronger(0),
               original=stronger(path['original']),sol=stronger(path['sol']),
               matched=stronger(Fraction(*path['expected'])),
               without_best=(path['standard']['without_best'] or 0)>0)
    extras={}
    for rate in RATES:
        q=path[rate]
        counts=Counter()
        for trade in q['ledger']:
            counts[trade[1]]+=trade[5]
        extras[rate]=dict(by_name=dict(counts),
                          without_best_name=None if q['net'] is None or not counts else
                          q['net']-max([0]+list(counts.values())),
                          other_sales=q['sales']-q['reference_sales'],
                          other_net=q['closed_net']-q['reference_net'])
    return dict(checks=valid,comparisons_pass=all(valid.values()),contributions=extras)


def check_all(screen,paths):
    periods={k:reason_summary(q,screen[k]) for k,q in paths.items()}
    assessment={}
    for group in a.REF:
        for arm in range(1,13):
            v,l=(a.label(group,arm,p) for p in a.PHASES)
            checks=dict(validation=periods[v]['comparisons_pass'],later=periods[l]['comparisons_pass'],
                        later_100=paths[l]['standard']['sales']>=100,
                        later_stress=(paths[l]['stress']['net'] or 0)>0)
            assessment[f'{group}|{arm}']=dict(**checks,passed=all(checks.values()))
    return dict(periods=periods,assessment=assessment)
