"""PIP-54 only. Walk the historical clock without consulting a future bar."""
from collections import Counter
from datetime import UTC,datetime
from math import floor
from lock import need

START = 8_000_000
LIMIT = 620_000
MODES = ('base','severe','loss','timer')
FEES = {'standard':(20,3100,1.), 'stress':(50,6200,1.),
        'lower':(10,310,1.), 'sale15':(20,3100,.9985)}


def principal(cash,fee):
    size=min(LIMIT,(min(820_000,cash//10)-2*fee)//10_000*10_000)
    return size if size>=420_000 else 0


def settle(stake,ratio,cost,mode,reason):
    bp,fee,haircut=cost
    paid=stake+fee
    if reason=='writeoff':
        need(ratio is None and mode=='loss','writeoff integrity')
        received=0
        raw=-stake
    else:
        need(ratio is not None and ratio>0,'sale requires a mark')
        discount=.90 if mode=='severe' and reason=='forced' else 1.
        received=floor(stake*((10000-bp)/10000)**2*ratio*haircut*discount)-fee
        raw=floor(stake*ratio)-stake
    net=received-paid
    return dict(paid=paid,received=received,raw=raw,net=net,friction=raw-net)


def attribution(net,values,tag):
    amount,label=max(((v,k) for k,v in values.items() if v>0),default=(0,''))
    total=sum(v for v in values.values() if v>0)
    return {tag+'_name':label,tag+'_amount':amount,
            tag+'_share_positive':round(amount/total,9) if total else None,
            tag+'_share_net':round(amount/net,9) if net and net>0 else None,
            'without_'+tag:net-amount if net is not None else None}


def replay(x,a,b,rule,scenario,mode,omit=None):
    need(rule in ('fixed','renew') and mode in MODES,'mode')
    need(168<=a<b<=x.n and a%6==b%6==0,'calendar')
    cost=FEES[scenario]
    fee=cost[1]
    delay=7 if mode=='severe' else 2
    cash=peak=START
    draw=0
    pending=held=first=waiting=None
    approved=False
    stats=Counter()
    events,gaps=[],[]
    for i in range(a,b):
        # At the beginning of i there is no information about its open or low.
        if i%6==0:
            stats['reviews']+=1
            if waiting is not None:
                stats['waiting_reviews']+=1
            else:
                observed,ranks=x.reviews[i]
                n=len(observed)-int(omit in observed)
                leader=next((k for k in ranks if k!=omit),None) if n>=4 else None
                if held and i+1==due and rule=='renew' and gap_count==0:
                    stats['renewal_reviews']+=1
                    approved=(leader==held[1] and due+96<b)
                    stats['approvals']+=int(approved)
                if n<4:
                    stats['no_quorum']+=1
                elif leader is None:
                    stats['no_pick']+=1
                elif held:
                    stats['busy']+=1
                elif i+97>=b:
                    stats['too_late']+=1
                elif (size:=principal(cash,fee))==0:
                    stats['too_small']+=1
                else:
                    pending=(i+1,leader,size)

        if pending and pending[0]==i:
            start,j,size=pending
            pending=None
            if not x.valid[j][i]:
                stats['missed_entry']+=1
            else:
                need(held is None and waiting is None and size+2*fee<=min(cash//10,820_000),'budget')
                held=(start,j,size,x.price(j,i))
                if first is None:
                    first=held
                cash-=size+fee
                due=i+96
                extensions=gap_count=0
                approved=False
        if held is None:
            continue
        start,j,size,p=held
        if not x.valid[j][i]:
            if waiting is None:
                gap_count+=1
                waiting=dict(symbol=x.symbols[j],entry=x.mark(start),stake=size,scheduled=x.mark(due),
                             extensions=extensions,first_gap=x.mark(i),missing=0,restarts=0,
                             first_return=None,resumed=None,eligible=None,wait=None,
                             disposition='unresolved',cash=cash,closed_before=len(events),
                             cancelled_approval=int(approved))
                gaps.append(waiting)
                r=None
            if r is not None:
                waiting['restarts']+=1
                r=None
            waiting['missing']+=1
            approved=False
            continue

        reason=None
        ratio=None
        if waiting is not None:
            if r is None:
                r=i
                if waiting['first_return'] is None:
                    waiting['first_return']=x.mark(i)
            if i<r+delay:
                continue
            need(i==r+delay and waiting['cash']==cash,'resumption clock')
            waiting.update(resumed=x.mark(r),eligible=x.mark(i),wait=(x.mark(i)-waiting['first_gap'])//3600)
            if mode=='timer':
                waiting['disposition']='resume_timer'
            elif mode=='loss':
                reason='writeoff'
                waiting['disposition']=reason
            else:
                reason='forced'
                ratio=x.price(j,i)/p
                waiting['disposition']=reason
            waiting=None

        if reason is None:
            q=x.price(j,i)
            if i==due and approved:
                need(rule=='renew' and gap_count==0 and due+96<b,'renewal integrity')
                due+=96
                extensions+=1
                approved=False
            if i>=due:
                ratio=q/p
                reason='post_time' if gap_count else 'time'
            elif x.price(j,i,2)<=.85*p:
                ratio=min(.85,q/p)
                reason='post_stop' if gap_count else 'stop'
                stats['worse_gaps']+=int(q<.85*p)
            else:
                continue
        amounts=settle(size,ratio,cost,mode,reason)
        cash+=amounts['received']
        peak=max(cash,peak)
        draw=max(draw,peak-cash)
        events.append(dict(decision=x.mark(start-1),symbol=x.symbols[j],entry=x.mark(start),
                           exit=x.mark(i),sale_at=x.mark(i) if ratio is not None else None,
                           reason=reason,stake=size,ratio=round(ratio,12) if ratio is not None else None,
                           **amounts,cash=cash,duration=i-start,extensions=extensions,
                           gap_count=gap_count,scheduled=x.mark(due)))
        held=None
        approved=False

    need(not pending and bool(held)==bool(waiting),'terminal state')
    unpriced=None
    exposure=dict(unpriced_at=None,open_entry=None,open_symbol='',open_stake=None,open_extensions=None,
                  open_hours=0)
    if held:
        unpriced=waiting['first_gap']
        waiting['wait']=(x.mark(b)-unpriced)//3600
        exposure=dict(unpriced_at=unpriced,open_entry=x.mark(start),open_symbol=x.symbols[j],
                      open_stake=size,open_extensions=extensions,open_hours=b-start)
    sales=[t for t in events if t['reason']!='writeoff']
    closed=sum(t['net'] for t in events)
    net=None if held else closed
    need(cash==START+closed-(held[2]+fee if held else 0),'cash reconciliation')
    buckets=('waiting_reviews','no_quorum','no_pick','busy','too_late','too_small','missed_entry')
    need(stats['reviews']==(b-a)//6==sum(stats[k] for k in buckets)+len(events)+int(bool(held)),
         'review accounting')
    asset,month,event=Counter(),Counter(),{}
    last=-1
    disjoint=0
    for t in events:
        asset[t['symbol']]+=t['net']
        month[datetime.fromtimestamp(t['exit'],UTC).strftime('%Y-%m')]+=t['net']
    for t in sales:
        event[str(t['exit'])]=t['net']
        if t['decision']-168*3600>last:
            last=t['exit']
            disjoint+=1
    by_reason=Counter(t['reason'] for t in events)
    measured=('reviews',*buckets,'worse_gaps','renewal_reviews','approvals')
    result=dict(entries=len(events)+int(bool(held)),sales=len(sales),wins=sum(t['net']>0 for t in sales),
                ordinary=by_reason['stop']+by_reason['time'],forced=by_reason['forced'],
                postgap=by_reason['post_stop']+by_reason['post_time'],
                stops=by_reason['stop']+by_reason['post_stop'],writeoffs=by_reason['writeoff'],
                net=net,closed_net=closed,sale_net=sum(t['net'] for t in sales),cash=cash,draw=draw,
                **exposure,**{k:stats[k] for k in measured},
                **{k:sum(t[k] for t in events) for k in ('paid','received','raw','friction')},
                extensions=sum(t['extensions'] for t in events)+(exposure['open_extensions'] or 0),
                extended_sales=sum(t['extensions']>0 for t in sales),
                extension_net=sum(t['net'] for t in sales if t['extensions']),
                disjoint=disjoint,close_100=sales[99]['exit'] if len(sales)>=100 else None,
                exposure_hours=sum(t['duration'] for t in events),
                stake_hours=sum(t['duration']*t['stake'] for t in events),
                max_hours=max((t['duration'] for t in events),default=0),
                episodes=len(gaps),missing_hours=sum(g['missing'] for g in gaps),
                wait_hours=sum(g['wait'] for g in gaps),restarts=sum(g['restarts'] for g in gaps),
                interrupted_net=sum(t['net'] for t in events if t['gap_count']),
                **attribution(net,event,'sale'),**attribution(net,asset,'asset'),**attribution(net,month,'month'))
    need(result['paid']+closed==result['received'] and result['raw']-result['friction']==closed,'proceeds')
    need(result['sales']==result['ordinary']+result['forced']+result['postgap'],'dispositions')
    return result,events,gaps,first
