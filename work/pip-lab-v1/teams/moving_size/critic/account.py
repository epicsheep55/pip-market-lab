"""PIP-205 synthetic event and cash-flow checks. No price files or services."""
from datetime import datetime,timedelta,timezone
from math import floor,isfinite

U=1_000_000
CENT=10_000
START=40_000*U
FLAT=3_100*U
OLD_CAP=4_100*U
RATES={'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}
UTC=timezone.utc
ZERO=datetime(2025,8,1,tzinfo=UTC)


def hour(y,m):
    return int((datetime(y,m,1,tzinfo=UTC)-ZERO)/timedelta(hours=1))


JOIN=hour(2026,2)
YEAR=hour(2026,8)
FULL=hour(2026,12)
EDGES=(0,JOIN,YEAR,FULL)
MONTHS=[hour(2025,m) for m in range(8,13)]+[hour(2026,m) for m in range(1,13)]


def stake(balance,moving):
    if not moving:
        return FLAT
    cents,_=divmod(balance*31,400*CENT)
    return cents*CENT


def fits(balance,p,moving,f):
    limit=balance*41//400 if moving else OLD_CAP
    return p>0 and p+2*f<=limit and 10*(p+2*f)<=balance


def recover(p,r,q,f):
    assert type(r) is float and isfinite(r) and r>0
    return floor(p*((1_000_000-q)/1_000_000)**2*r)-f


def timed(d,r):
    return d,d+25,float(r),'time'


def stopped(d,k=1,r=.85):
    return d,d+k,float(r),'stop'


def validate(rows):
    previous=-1
    for d,s,r,reason in rows:
        if not (0<=d<FULL and d%6==0 and previous<d):
            raise ValueError('decision clock')
        end=next(cut for cut in EDGES if cut>d)
        if d+25>=end:
            raise ValueError('original calendar cutoff')
        if type(r) is not float or not isfinite(r) or r<=0:
            raise ValueError('incomplete price')
        if reason=='stop':
            if not (1<=s-d<=24 and r<=.85 and (s>d+1 or r==.85)):
                raise ValueError('stop')
        elif reason!='time' or s!=d+25:
            raise ValueError('scheduled close')
        previous=s


def simulate(rows,rate='standard',moving=True,cut=FULL):
    """Clock labels are whole hours after 2025-08-01 00 UTC in these tests only."""
    assert cut in (YEAR,FULL)
    original=[row for row in rows if row[0]<cut]
    validate(original)
    q,f=RATES[rate]
    block=None
    fills=[]
    realized=peak=START
    draw=0
    for d,s,r,reason in original:
        p=stake(realized,moving)
        if not fits(realized,p,moving,f):
            block=d
            break
        debit=p+f
        credit=recover(p,r,q,f)
        pnl=credit-debit
        raw=floor(p*r)-p
        assert pnl==raw-2*f-(floor(p*r)-recover(p,r,q,0))
        fills.append(dict(d=d,s=s,p=p,net=pnl,buy=d+1,debit=debit,credit=credit,
                          gross=raw,reason=reason,open=realized,over=p+2*f>OLD_CAP))
        realized+=pnl
        peak=max(realized,peak)
        draw=max(draw,peak-realized)
        assert realized>=0
    monthly=[]
    cash=settled=START
    for a,b in zip(MONTHS,MONTHS[1:]):
        if b>cut or (block is not None and block<b):
            break
        purchases=[x for x in fills if a<=x['buy']<b]
        sales=[x for x in fills if a<=x['s']<b]
        debits=sum(x['debit'] for x in purchases)
        credits=sum(x['credit'] for x in sales)
        net=sum(x['net'] for x in sales)
        carry=sum(x['debit'] for x in fills if x['buy']<b<=x['s'])
        opening=settled
        settled+=net
        cash+=credits-debits
        assert cash+carry==settled
        monthly.append(dict(opening=opening,net=net,buys=len(purchases),sales=len(sales),
                            debit=debits,credit=credits,end=settled,cash=cash,carry=carry))
    summaries=dict(n=len(fills),wins=sum(t['net']>0 for t in fills),
                   stops=sum(t['reason']=='stop' for t in fills),
                   gross=sum(t['gross'] for t in fills),fixed=2*f*len(fills),
                   debits=sum(t['debit'] for t in fills),credits=sum(t['credit'] for t in fills),
                   draw=draw,peak=peak,old_violations=sum(t['over'] for t in fills),
                   floor=min((t['p'] for t in fills),default=None),
                   ceiling=max((t['p'] for t in fills),default=None),blocked=block)
    assert summaries['credits']-summaries['debits']==realized-START
    summaries['proportional']=summaries['gross']-summaries['fixed']-(realized-START)
    assert summaries['proportional']>=0
    if block is not None:
        summaries.update({k:None for k in ('net','end','best','best_d','four','ten','neg','pos')})
    else:
        assert settled==cash==realized
        best=max((x for x in fills if x['net']>0),key=lambda t:t['net'],default=None)
        summaries.update(net=realized-START,end=realized,best=best['net'] if best else 0,
                         best_d=best['d'] if best else None,
                         four=sum(m['net']>=4_000*U for m in monthly),
                         ten=sum(m['net']>=10_000*U for m in monthly),
                         neg=sum(m['net']<0 for m in monthly),pos=sum(m['net']>0 for m in monthly))
    return summaries,fills,monthly


def compare(rows,rate='standard',moving=True,cut=FULL):
    original=simulate(rows,rate,moving,cut)
    summary=original[0]
    if summary['blocked'] is not None:
        return original,None
    trimmed=[r for r in rows if r[0]!=summary['best_d']]
    revised=simulate(trimmed,rate,moving,cut)
    return original,revised


def passive(price,cut,rate='standard'):
    quotes=[price(h) for h in range(1,cut)]
    if any(v is None or not isfinite(v) or v<=0 for v in quotes):
        return None
    q,f=RATES[rate]
    return recover(FLAT,quotes[-1]/quotes[0],q,f)-FLAT-f


def target_trade(d,expected,p=FLAT,rate='standard'):
    """An artificial exit chosen to exercise a prescribed bookkeeping boundary."""
    q,f=RATES[rate]
    raw=(p+2*f+expected+.25)/(p*((1_000_000-q)/1_000_000)**2)
    assert recover(p,raw,q,f)-p-f==expected
    return timed(d,raw)
