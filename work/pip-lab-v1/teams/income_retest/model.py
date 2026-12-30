"""Frozen PIP-217 economics. Pure Python, no network, no external packages."""
from collections import Counter, namedtuple
from datetime import datetime, UTC
from decimal import Decimal as M, getcontext, ROUND_FLOOR, ROUND_CEILING
from pathlib import Path
from statistics import fmean
from math import sqrt
import json
from hashlib import sha256
import sys

assert sys.version_info[:2] == (3,12)
getcontext().prec = 60
ROOT = Path(__file__).resolve().parent
SYMS = 'BNB BTC ETH SOL TAO XRP ZEC'.split()
H = 3600
ZERO, CENT, INITIAL, TARGET = M(0), M('.01'), M(40000), M(4000)
FEE, STOP, ALLOC = M('.001'), M('.85'), M('.0775')
def epoch(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp())
def utc(t):
    return datetime.fromtimestamp(t, UTC).strftime('%Y-%m-%dT%HZ')
def month(t):
    return utc(t)[:7]
WARM, START, YR, PRIOR, END = map(epoch,['2025-07-25','2025-08-01','2026-08-01','2026-12-01','2026-12-28'])
PERIODS = [('year',START,YR,12),('following',YR,PRIOR,4),('sixteen',START,PRIOR,16),('partial',PRIOR,END,0),('all',START,END,0)]
Candle = namedtuple('Candle','o h l c v t')
Spec = namedtuple('Spec','tick step qmin qmax low high')
def digest(path):
    return sha256(path.read_bytes()).hexdigest()
def pins(name):
    doc=json.loads((ROOT/name).read_text('ascii'))
    assert doc['sha256']
    for f,h in doc['sha256'].items():
        assert digest(ROOT/f)==h, (name,f,'unmatched file')
    return doc
def rules():
    p=ROOT.parent/'spot_fit_213'
    r={}
    for a in json.loads((p/'kucoin_rules.json').read_text('utf8'))['items']:
        s=a['baseCurrency']
        assert s in SYMS and s not in r and a['enableTrading']
        assert a['symbol']==s+'-USDT' and a['quoteCurrency']==a['feeCurrency']=='USDT'
        assert M(a['takerFeeCoefficient'])==1
        r[s]=Spec(M(a['priceIncrement']),M(a['baseIncrement']),M(a['baseMinSize']),M(a['baseMaxSize']),max(M(a['minFunds']),M(a['quoteMinSize'])),M(a['quoteMaxSize']))
        assert min(r[s])>0
    q={a['symbol']:a for a in json.loads((p/'kucoin_quotes.json').read_text('utf8'))['items']}
    assert sorted(r)==SYMS
    for s in SYMS:
        a=q[s+'-USDT']
        assert M(a['takerFeeRate'])==FEE and M(a['takerCoefficient'])==1
    return r

def load_one(path,first=WARM,last=END):
    payload=path.read_bytes()
    assert payload.endswith(b'\n') and b'\r' not in payload
    rows=payload.decode('ascii').splitlines()
    assert rows[0]=='epoch,open,high,low,close,volume,turnover'
    prev=first-H
    invalid=[]
    out={}
    for row in rows[1:]:
        cols=row.split(',')
        assert len(cols)==7 and cols[0].isdigit()
        t=int(cols[0])
        assert first<=t<last and t%H==0 and t>prev
        prev=t
        try:
            a=Candle(*map(M,cols[1:]))
            assert all(x.is_finite() and x>0 for x in a)
            assert a.l<=min(a.o,a.c)<=max(a.o,a.c)<=a.h
        except (ArithmeticError,ValueError,AssertionError):
            invalid.append(t)
            continue
        out[t]=a
    missing=sorted(set(range(first,last,H))-out.keys()-set(invalid))
    return out,dict(accepted=len(out),invalid=invalid,missing=missing,sha256=digest(path))
def load():
    meta={}
    books={}
    for s in SYMS:
        books[s],meta[s]=load_one(ROOT.parent.parent/'venue_public'/(s+'.csv'))
    return books,meta

def features(c):
    last=c[-1]
    changes=[c[i]-c[i-1] for i in range(-14,0)]
    gross=sum(abs(x) for x in changes)
    rsi=sum(max(x,0) for x in changes)/gross if gross else .5
    mu=fmean(c[-24:])
    sig=sqrt(fmean((x-mu)**2 for x in c[-24:]))
    return last/c[-7]-1,last/c[-25]-1,(last-mu)/sig if sig>0 else 0.,rsi

def winner(items):
    breadth=sum(v[1]>0 for v in items.values())/len(items)
    ranks=[]
    for s,(r6,r24,z,rsi) in items.items():
        if breadth>=.6 and r6>0 and r24>0:
            ranks.append((-r24,s))
        if breadth<=.4 and z< -1.75 and rsi<.4:
            ranks.append((z,s))
    return min(ranks)[1] if ranks else None

class Picker:
    def __init__(self,books):
        self.books=books
        self.cache={}
    def __call__(self,t):
        if t not in self.cache:
            items={}
            for s in SYMS:
                b=self.books[s]
                try:
                    c=[float(b[i].c) for i in range(t-168*H,t,H)]
                except KeyError:
                    return 'missing'
                items[s]=features(c)
            self.cache[t]=winner(items)
        return self.cache[t]

def cents(x):
    return x.quantize(CENT,rounding=ROUND_FLOOR)
def adjust(p,r,bp,buy=False):
    side=1 if buy else -1
    return (p*(10000+side*bp)/10000/r.tick).to_integral_value(rounding=ROUND_CEILING if buy else ROUND_FLOOR)*r.tick
def leg(r,p,q):
    if p<=0 or p%r.tick: return 'tick'
    if q<r.qmin or q>r.qmax or q%r.step: return 'base'
    if q*p<r.low or q*p>r.high: return 'notional'
    return None
def buy_test(raw,turn,r,bp,budget,cap=True):
    p=adjust(raw,r,bp,True)
    q=(budget/(p*(1+FEE)*r.step)).to_integral_value(rounding=ROUND_FLOOR)*r.step
    amount=q*p
    cost=amount*(1+FEE)
    assert cost<=budget<(q+r.step)*p*(1+FEE)
    stop=adjust(p*STOP,r,bp)
    fail=leg(r,p,q)
    if not fail and leg(r,stop,q):
        fail='stress_'+leg(r,stop,q)
    if not fail and cap and amount*100>turn:
        fail='turnover'
    return dict(price=p,quantity=q,debit=cost,budget=budget,gross=amount,turnover=turn,fail=fail)
def exit_point(t,b,h):
    if t==h['E']+24*H:
        return 'time',b.o
    level=h['buy']*STOP
    if b.l<=level:
        return 'stop',min(level,b.o)
    return None,None
def pay_due(cash,settled):
    return cents(max(ZERO,min(TARGET,cash,settled-INITIAL)))
def risk(points,start,base):
    peak=base
    peak_t=start
    dd=pct=ZERO
    dd_from=dd_to=p_from=p_to=start
    dd_peak=dd_low=p_peak=p_low=base
    for t,x in points:
        if x>peak:
            peak=x
            peak_t=t
        if peak-x>dd:
            dd=peak-x
            dd_from,dd_to,dd_peak,dd_low=peak_t,t,peak,x
        if (peak-x)/peak>pct:
            pct=(peak-x)/peak
            p_from,p_to,p_peak,p_low=peak_t,t,peak,x
    return dict(peak=peak,peak_hour=utc(peak_t),drawdown=dd,from_hour=utc(dd_from),to_hour=utc(dd_to),high=dd_peak,low=dd_low,
                drawdown_fraction=pct,pct_from_hour=utc(p_from),pct_to_hour=utc(p_to),pct_high=p_peak,pct_low=p_low)

def replay(books,rules,picker,slots,bp,mode,start=START,end=END,fixed=None):
    assert slots in (1,3) and mode in ('pay','retain')
    cash=INITIAL
    cum_pay=ZERO
    opened={}
    pending=None
    unresolved=None
    counts=Counter()
    months=[]
    sales=[]
    scans=[]
    points=[]
    rolling=INITIAL
    month_start=0
    peak_open=0
    peak_debits=ZERO
    low_cash=INITIAL
    def economic():
        return cash+sum((p['debit'] for p in opened.values()),ZERO)
    def review(t):
        budget=cents(economic()*ALLOC)
        scan=dict(D=t,hour=utc(t),settled=economic(),cash=cash,open_count=len(opened),initial_cap=budget)
        scans.append(scan)
        if len(opened)>=slots: scan['status']='full'
        elif cash<budget or budget<=0: scan['status']='cash'
        elif t+25*H>=END: scan['status']='late'
        else:
            s=picker(t) if fixed is None else fixed[t]
            scan['symbol']=s
            if s=='missing': scan['status']='missing_history'
            elif not s: scan['status']='no_signal'
            elif s in opened: scan['status']='same_name'
            else:
                prev=books[s].get(t-H)
                if prev is None:
                    scan['status']='missing_history'
                else:
                    proof=buy_test(prev.c,prev.t,rules[s],bp,budget)
                    scan.update({('D_'+k):v for k,v in proof.items()})
                    if proof['fail']: scan['status']='close_'+proof['fail']
                    else:
                        scan['status']='await_open'
                        return scan
        return None

    for t in range(start,end,H):
        if (t-start)%(6*H)==0 and (fixed is None or t in fixed):
            assert pending is None
            pending=review(t)
        if pending and pending['D']+H==t:
            s=pending['symbol']
            b,prev=books[s].get(t),books[s].get(t-H)
            budget=min(pending['initial_cap'],cents(economic()*ALLOC))
            if b is None or prev is None: pending['status']='missing_entry'
            elif budget>cash or budget<=0: pending['status']='cash_open'
            else:
                gate=buy_test(b.o,prev.t,rules[s],bp,budget)
                pending.update({('E_'+k):v for k,v in gate.items()})
                if gate['fail']:
                    pending['status']='open_'+gate['fail']
                else:
                    assert len(opened)<slots and s not in opened
                    pending['status']='accepted'
                    opened[s]=dict(D=pending['D'],symbol=s,E=t,buy=gate['price'],quantity=gate['quantity'],budget=budget,
                                   debit=gate['debit'],raw_buy=b.o,prior_turnover=prev.t)
                    cash-=gate['debit']
                    assert cash>=ZERO
                    low_cash=min(low_cash,cash)
                    peak_open=max(peak_open,len(opened))
                    peak_debits=max(peak_debits,economic()-cash)
            pending=None
        # Resolve all sale hours as one economic observation, with each debit reserved exactly once.
        liquidation=ZERO
        for s,h in list(opened.items()):
            b=books[s].get(t)
            if b is None:
                unresolved=(t,s,'missing_held')
                break
            side,raw=exit_point(t,b,h)
            q=h['quantity']
            if side:
                sell=adjust(raw,rules[s],bp)
                fail=leg(rules[s],sell,q)
                prev=books[s].get(t-H)
                if fail or prev is None:
                    unresolved=(t,s,fail or 'missing_prior')
                    break
                credit=sell*q*(1-FEE)
                net=credit-h['debit']
                fees=q*(sell+h['buy'])*FEE
                move=(raw-h['raw_buy'])*q
                adjustment=(raw+h['raw_buy'])*q*bp/10000
                rounding=move-net-adjustment-fees
                assert rounding>=0
                sale=dict(**h,exit=t,reason=side,raw_exit=raw,sell=sell,credit=credit,net=net,fees=fees,move=move,adjustment=adjustment,
                          rounding=rounding,exit_turnover=prev.t,over=sell*q*100>prev.t,
                          combined_over=(sell+(h['buy'] if h['E']==t else ZERO))*q*100>prev.t,
                          gap=(side=='stop' and raw<h['buy']*STOP))
                sales.append(sale)
                cash+=credit
                del opened[s]
            else:
                px=adjust(b.c,rules[s],bp)
                if leg(rules[s],px,q):
                    counts['unavailable_mark']+=1
                    liquidation=None
                elif liquidation is not None:
                    liquidation+=px*q*(1-FEE)
        if unresolved: break
        closing=(datetime.fromtimestamp(t+H,UTC).day==1 and (t+H)%(24*H)==0)
        payout=pay_due(cash,economic()) if mode=='pay' and closing else ZERO
        cash-=payout
        cum_pay+=payout
        low_cash=min(low_cash,cash)
        settled=economic()
        marked=cash+liquidation if liquidation is not None else None
        points.append((t,settled+cum_pay,marked+cum_pay if marked is not None else None,cash,settled,marked,cum_pay,len(opened)))
        if closing or t+H==end:
            current=sales[month_start:]
            net=sum((s['net'] for s in current),ZERO)
            assert settled==rolling+net-payout
            assert sum((p['debit'] for p in opened.values()),ZERO)==settled-cash
            months.append(dict(month=month(t),settled=settled,cash=cash,net=net,paid=payout,sales=len(current),stops=sum(s['reason']=='stop' for s in current),
                               open_debits=settled-cash,open_count=len(opened),marked=marked,complete=closing,wins=sum(s['net']>0 for s in current),
                               fees=sum((s['fees'] for s in current),ZERO),over=sum(s['over'] for s in current)))
            month_start=len(sales)
            rolling=settled
    if (opened or pending) and unresolved is None:
        raise ValueError('unexpected order outside horizon')
    counts.update(x['status'] for x in scans)
    if not unresolved:
        assert sum(s['net'] for s in sales)==cash+cum_pay-INITIAL
        assert counts['accepted']==len(sales)
    return dict(points=points,months=months,sales=sales,scans=scans,counts=dict(counts),unresolved=unresolved,
                peak_open=peak_open,peak_debits=peak_debits,low_cash=low_cash)
