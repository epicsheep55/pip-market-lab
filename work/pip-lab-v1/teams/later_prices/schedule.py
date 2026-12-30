"""Signal and order timing, independent of the fixed-cost accounting."""
from collections import Counter
from local import check, NAMES, H, endpoints, ym


def rankings(rules,bars,a,b):
    check(tuple(sorted(bars))==NAMES)
    check(all(len(v)==168+(b-a)//H for v in bars.values()))
    output=[]
    for d in range(a,b,6*H):
        j=(d-a)//H
        # The slice ends just before D, even on the first review after July.
        trailing=[bars[s][j:j+168] for s in NAMES]
        features=[rules.row(x) if all(x) else None for x in trailing]
        i=rules.pick(11,features,NAMES,None)
        n=sum(v is not None for v in features)
        rising=sum(v is not None and v[2]>0 for v in features)
        check(n>=4 or i is None)
        output.append([d,n,rising,None if i is None else NAMES[i]])
    return output


def calendar(reviews,a,b,bar):
    """Order in D, then observe D. No sale can free the decision in the same hour."""
    check([r[0] for r in reviews]==list(range(a,b,6*H)))
    history,events=[],[]
    ticket,entry,frozen=None,None,False
    for h in range(a,b,H):
        if (h-a)%(6*H)==0:
            row=reviews[(h-a)//(6*H)]
            symbol=row[-1]
            if frozen:
                code='frozen'
            elif symbol is None:
                code='quiet'
            elif ticket is not None:
                code='busy'
            elif h+25*H>=b:
                code='late'
            else:
                code='ordered'
                ticket=[h,symbol,h+H,None,None,None]
                events.append(ticket)
            history.append([*row,code])
        if ticket is None or h<ticket[2]:
            continue
        d,s,entered=ticket[:3]
        row=bar(s,h)
        expires=h==entered+24*H
        check(entered<=h<=entered+24*H)
        if row is None:
            why='no_entry' if entry is None else 'exit_missing' if expires else 'held_missing'
            frozen=entry is not None
            ticket[3:]=[h,why,None]
            ticket=entry=None
            continue
        op,low=row
        check(0<low<=op)
        if entry is None:
            check(h==entered)
            entry=op
        if expires:
            why,ratio='time',op/entry
        elif low<=entry*.85:
            why,ratio='stop',min(.85,op/entry)
        else:
            continue
        ticket[3:]=[h,why,ratio.hex()]
        ticket=entry=None
    check(ticket is None and len(events)==sum(row[4]=='ordered' for row in history))
    check(all(x[3]<y[0] for x,y in zip(events,events[1:])))
    sol=[bar('SOLUSDT',h) for h in range(a+H,b,H)]
    ratio=(sol[-1][0]/sol[0][0]).hex() if all(sol) else None
    return dict(reviews=history,events=events,sol_ratio=ratio)


def run_clock(rules,bars,window):
    a,b=endpoints(window)
    def quote(s,h):
        row=bars[s][168+(h-a)//H]
        return (row[0],row[2]) if row else None
    return calendar(rankings(rules,bars,a,b),a,b,quote)


def complete(data):
    return data['sol_ratio'] is not None and all(x[5] is not None for x in data['events'])


def describe(data):
    rows=data['reviews']
    events=data['events']
    a,b=rows[0][0],rows[-1][0]+6*H
    clocks=sum(r[0]+25*H<b for r in rows)
    stop_saved=sum(4-(x[3]-x[0])//(6*H) for x in events[:-1] if x[4]=='stop')
    occupied=sum((x[3]-x[2])//H+int(x[4]=='stop') for x in events if x[5] is not None)
    return dict(start=a,until=b,hours=(b-a)//H,reviews=len(rows),signals=sum(x[3] is not None for x in rows),
                codes=dict(Counter(x[4] for x in rows)),outcomes=dict(Counter(x[4] for x in events)),
                trades_by_name=dict(Counter(x[1] for x in events)),admissible=clocks,
                timed_capacity=(clocks+4)//5,slots_saved_before_last_order=stop_saved,
                max_with_saved_slots=(clocks+4+stop_saved)//5,observed_risk_hours=occupied,
                by_sale_month=dict(Counter(ym(x[3]) for x in events if x[5] is not None)),
                eligible_counts={str(k):v for k,v in Counter(x[1] for x in rows).items()})
