"""PIP-200. No observations. Artificial relative hour 0 is the window's left edge."""
from datetime import datetime,timedelta,timezone
from math import nextafter,inf,sqrt
from statistics import fmean

ZERO=datetime(2026,8,1,tzinfo=timezone.utc)
END=datetime(2026,12,1,tzinfo=timezone.utc)
H=int((END-ZERO)/timedelta(hours=1))
NAMES=('BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT')


def stamp(h):
    return ZERO+timedelta(hours=h)


def choose(vectors):
    """Only fields r24, r6, z and RSI used by rule 11. Original order breaks ties."""
    names=[(NAMES[i],v) for i,v in enumerate(vectors) if v is not None]
    n=len(names)
    up=sum(v[0]>0 for name,v in names)
    ranked=[]
    if n>=4:
        for name,(r24,r6,z,rsi) in names:
            if up*5>=3*n and r24>0 and r6>0:
                ranked.append((name,r24))
            if up*5<=2*n and z< -1.75 and rsi<.40:
                ranked.append((name,-z))
    return n,up,max(ranked,key=lambda r:r[1],default=(None,None))[0]


def features(t,bar):
    """Artificial bars are (open,low,close) with positive quote volume by construction."""
    history=[bar(i) for i in range(t-168,t)]
    if any(row is None for row in history):
        return None
    cl=[row[2] for row in history]
    assert len(cl)==168 and min(cl)>0
    last=cl[-1]
    mean=fmean(cl[-24:])
    sd=sqrt(fmean((c-mean)**2 for c in cl[-24:]))
    increments=[b-a for a,b in zip(cl[-15:-1],cl[-14:])]
    assert len(increments)==14
    denom=sum(abs(v) for v in increments)
    return (last/cl[-25]-1,last/cl[-7]-1,(last-mean)/sd if sd else 0,
            sum(max(0,v) for v in increments)/denom if denom else .5)


def calendar(horizon,leader,bar):
    """Advance the clock one hour. A review observes events strictly before that hour."""
    reviews={}
    events={}
    active=None
    entry=None
    frozen=False
    for hour in range(horizon):
        if hour%6==0:
            winner=leader(hour)
            if frozen:code='frozen'
            elif winner is None:code='quiet'
            elif active is not None:code='busy'
            elif hour+25>=horizon:code='late'
            else:
                code='ordered'
                active=hour
                entry=None
            reviews[hour]=(winner,code)
        if frozen or active is None or active==hour:
            continue
        row=bar(hour)
        elapsed=hour-active
        assert 1<=elapsed<=25
        if row is None:
            if elapsed==1:
                events[active]=(hour,'no_entry',None)
                active=None
            else:
                frozen=True
                events[active]=(hour,'exit_missing' if elapsed==25 else 'held_missing',None)
            continue
        opening,low,_=row
        if elapsed==1:
            entry=opening
        if elapsed==25:
            events[active]=(hour,'time',opening/entry)
        elif low<=.85*entry:
            events[active]=(hour,'stop',min(.85,opening/entry))
        else:
            continue
        active=None
    assert active is None or frozen
    assert len(events)==sum(code=='ordered' for name,code in reviews.values())
    return reviews,events


def sol(horizon,bar):
    readings=[bar(h) for h in range(1,horizon)]
    if None in readings:
        return None
    return readings[-1][0]/readings[0][0]


def signal_checks():
    a,b=NAMES[:2]
    pos=(.02,.01,0,.50)
    pos_decline=(.03,0,0,.50)
    flat=(0,0,0,.5)
    edge=(-.03,-.02,-1.75,.39)
    below=(*edge[:2],nextafter(-1.75,-inf),.39)
    rsi_edge=(*below[:3],.4)
    assert choose([pos]*3+[None]*4)==(3,3,None)
    assert choose([pos]*3+[flat]*2+[None]*2)==(5,3,a)
    assert choose([pos_decline,pos,pos,flat,flat,None,None])==(5,3,b)
    assert choose([below,edge,pos,pos,flat,None,None])==(5,2,a)
    assert choose([edge,rsi_edge,pos,pos,flat,None,None])==(5,2,None)
    assert choose([below,below,pos,pos,None,None,None])==(4,2,None)
    assert choose([pos]*4+[flat]*3)==(7,4,None)
    assert choose([pos]*5+[flat]*2)==(7,5,a)
    assert choose([below]*5+[pos]*2)==(7,2,a)
    assert choose([below]*4+[pos]*3)==(7,3,None)
    read=[]
    def tap(h):
        read.append(h)
        return (100,99,99 if h==-1 else 100)
    row=features(0,tap)
    assert read==list(range(-168,0)) and row[3]==0 and row[2]<-1.75
    assert choose([row]*7)==(7,0,a)
    assert features(0,lambda t: None if t==-168 else tap(t)) is None
    assert stamp(-168)==datetime(2026,7,25,tzinfo=timezone.utc)
    return dict(first_history=stamp(-168).isoformat(),last_observed_at_first=stamp(-1).isoformat(),
                tested='four-history floor, strict z, RSI, breadth boundaries, original order, six-hour sign')


def event_checks():
    def test(overrides,length=60,signals=None):
        winner=lambda h:NAMES[0] if signals is None or h in signals else None
        return calendar(length,winner,lambda h:overrides.get(h,(100,99,100)))
    def bar(op,low):
        return op,low,op
    review,events=test({6:bar(100,85)})
    assert events[0]==(6,'stop',.85) and review[6][1]=='busy' and review[12][1]=='ordered'
    changed,_=test({6:bar(100,86)})
    assert changed[0]==review[0] and changed[6]==review[6] and changed[12][1]=='busy'
    assert test({5:bar(100,85)})[0][6][1]=='ordered'
    assert test({1:bar(100,85)})[1][0]==(1,'stop',.85)
    assert test({24:bar(72,64),25:None})[1][0]==(24,'stop',.72)
    assert test({25:bar(72,64)})[1][0]==(25,'time',.72)
    assert test({25:bar(150,64)})[1][0]==(25,'time',1.5)
    assert test({1:bar(100,nextafter(85,inf))})[1][0]==(25,'time',1.)
    blank,drop=test({1:None})
    assert drop[0]==(1,'no_entry',None) and blank[6][1]=='ordered'
    held,unknown=test({6:None},signals={0,6})
    assert unknown=={0:(6,'held_missing',None)} and held[6][1]=='busy'
    assert held[12][1]=='frozen' and held[54][1]=='frozen'
    expired,unknown=test({25:None})
    assert unknown=={0:(25,'exit_missing',None)} and expired[30][1]=='frozen'
    assert test({},25)[0][0][1]=='late' and test({},26)[0][0][1]=='ordered'
    assert test({},26,signals={0})[0][6][1]=='quiet'
    assert test({},26)[0][6][1]=='busy'
    passive=lambda t: (t+1,1,t+1)
    assert sol(60,passive)==30 and sol(60,lambda t:None if t==28 else passive(t)) is None
    assert sol(60,lambda t:None if t==0 else passive(t))==30
    return dict(no_reuse=True,entry_stop=True,final_held_gap_ratio=.72,
                expiry_low_ignored=True,canceled_no_fill=True,held_and_expiry_freeze=True,
                benchmark_intermediate_gap_incomplete=True,source_gap_precludes_claim=True)


def artificial(early):
    """All seven artificial symbols have the same steadily increasing close.

    Inject a first-hour lower wick every six hours for only the first early buys.
    No decision can observe its own future wick. These are deliberately extreme fixtures.
    """
    lows={h*6+1 for h in range(early)}
    price={h:100*1.002**h for h in range(-168,H+1)}
    def bar(h):
        return price[h],price[h]*(.84 if h in lows else .999),price[h+1]
    def all_seven(t):
        vector=features(t,bar)
        count,up,name=choose([vector]*7)
        assert (count,up,name)==(7,7,NAMES[0])
        return name
    reviews,sales=calendar(H,all_seven,bar)
    return reviews,[(d,h,r,NAMES[0],why) for d,(h,why,r) in sales.items()],sol(H,bar)


def capacity():
    assert H==2928 and len(range(0,H,6))==488
    ticks=[h for h in range(0,H,6) if h+25<H]
    assert len(ticks)==484 and ticks[-1]==2898
    spots=len(ticks)
    # Vary the number of early stops. A timed exit needs five review ticks
    # before another order. A stop consumes one to five, including the sale tick.
    waits={t:next(i for i in range(1,6) if i*6>t) for t in range(1,26)}
    assert [waits[t] for t in (1,5,6,11,12,17,18,23,24,25)]==[1,1,2,2,3,3,4,4,5,5]
    dp=[[0]*6 for _ in range(spots+1)]
    for available in range(1,spots+1):
        for cap in range(6):
            options=[dp[available-1][cap],1+dp[max(available-5,0)][cap]]
            if cap:
                options.extend(1+dp[max(available-w,0)][cap-1] for w in set(waits.values()))
            dp[available][cap]=max(options)
    assert dp[-1]==[97,98,99,100,100,101]
    actual=[]
    for early in range(6):
        reviews,rows,ratio=artificial(early)
        assert len(rows)==dp[-1][early]
        assert sum(row[-1]=='stop' for row in rows)==early
        assert all(y[0]>x[1] for x,y in zip(rows,rows[1:]))
        assert len(reviews)==488 and rows[-1][0]<=2898 and rows[-1][1]<H
        actual.append(dict(early_stops=early,sales=len(rows),last_decision=rows[-1][0],last_exit=rows[-1][1]))
    assert actual[3]['last_decision']==ticks[-1] and actual[3]['last_exit']==2923
    return dict(hours=H,reviews=488,admissible_starts=spots,last_start=stamp(ticks[-1]).isoformat(),
                saved_ticks_needed_for_100=99*5-(spots-1),saved_ticks_needed_for_101=100*5-(spots-1),
                sale_offsets_and_ticks_saved={t:5-w for t,w in waits.items()},synthetic_witnesses=actual)
