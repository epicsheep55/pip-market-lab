"""PIP-48 independent event-order reconstruction. Pure stdlib. No lead imports."""
from array import array
from collections import Counter
from datetime import UTC, datetime
import csv
from math import isfinite
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGIN = int(datetime(2024,1,1,tzinfo=UTC).timestamp())
def hour(y,m):
    return (int(datetime(y,m,1,tzinfo=UTC).timestamp())-ORIGIN)//3600

A, B, C = hour(2024,2), hour(2025,7), hour(2026,12)
GROUPS = {k: tuple(s+'USDT' for s in symbols.split()) for k,symbols in (
    ('upper','ADA AVAX BNB BTC ETH SOL XRP'), ('next','DOGE DOT ICP LINK MATIC TON TRX'))}
RATES = {'standard': (.998,3100,1.), 'lower': (.999,310,1.),
         'stress': (.995,6200,1.), 'sale15': (.998,3100,.9985)}
CAPITAL = 8_000_000

def at(i):
    return ORIGIN + 3600*i if i is not None else None

def ensure(ok, reason):
    if not ok:
        raise ValueError(reason)

def tape(stream, group):
    data = {sym: tuple(array('d',[0.])*C for _ in range(3)) for sym in GROUPS[group]}
    rows = csv.reader(stream, strict=True)
    ensure(next(rows) == ['symbol','utc','open','high','low','close'], 'bad header')
    prev = ('',-1)
    for sym, raw, op, hi, lo, cl in rows:
        dt = int(raw)-ORIGIN
        ix, remain = divmod(dt,3600)
        ensure(sym in data and 0 <= ix < C and not remain and (sym,ix)>prev,'input symbol or hour')
        o,h,l,c = tuple(map(float,(op,hi,lo,cl)))
        ensure(0<l<=min(o,c)<=max(o,c)<=h and all(map(isfinite,(o,h,l,c))), 'bad OHLC')
        opening,low,close = data[sym]
        opening[ix],low[ix],close[ix] = o,l,c
        prev = sym,ix
    return data

def history(bars, start, end):
    """Score completed history only. Missing prices are encoded as zero."""
    schedule = {}
    for i in range(start,end,6):
        scores = {}
        for sym,(_,_,close) in bars.items():
            past = close[i-168:i]
            ensure(len(past)==168,'insufficient warmup')
            if 0 in past:
                continue
            week = past[-1]/past[0]-1
            short = past[-1]/past[-73]-1
            scores[sym] = week + short/2 if week>0 and short>0 else 0.
        schedule[i] = scores
    return schedule

def grade(scores, omit):
    available = sorted(s for s in scores if s != omit)
    if len(available)>=4:
        best = max(available,key=scores.get)
        if scores[best]>0:
            return len(available),best
    return len(available),''

def ticket(cash, rate):
    fee = RATES[rate][1]
    for cents in range(62,41,-1):
        size = cents*10000
        if size+2*fee<=820000 and (size+2*fee)*10<=cash:
            return size
    return 0

def value(size, ratio, rate):
    keep, charge, haircut = RATES[rate]
    paid = size+charge
    recovered = int(size*(keep*keep)*ratio*haircut)-charge
    raw = int(size*ratio)-size
    profit = recovered-paid
    return dict(paid=paid, received=recovered, net=profit, raw=raw, friction=raw-profit)

def hold(series, first, last, rate):
    if not first:
        return dict.fromkeys(('symbol','entry','exit','stake','missing_hours','first_gap','net','cash'))
    sym, i, size = first
    prices = series[sym][0]
    n = prices[i:last+1].count(0.)
    failed = prices.index(0.,i,last+1) if n else None
    net = None if n else value(size,prices[last]/prices[i],rate)['net']
    return dict(symbol=sym,entry=at(i),exit=at(last),stake=size,missing_hours=n,
                first_gap=at(failed), net=net,cash=CAPITAL+net if net is not None else None)

def trace(bars, schedule, horizon, symbol, entered, size, rate, renew, cash):
    """Walk one investment lease by lease. Return settlement, missing hour or stop."""
    opening, low, _ = bars[symbol]
    cost = opening[entered]
    expires = entered+96
    approval_log = []
    original = None
    rolls = 0
    cursor = entered
    while True:
        # Scan up to the hour before the renewal decision first.
        for h in range(cursor,expires-1):
            if not opening[h]:
                return h,'missing',None,rolls,approval_log,original
            if low[h]<=cost*.85:
                return h,'stop',min(.85,opening[h]/cost),rolls,approval_log,original
        check = expires-1
        if renew:
            n,top = schedule[check]
            if n<4: why = 'quorum'
            elif not top: why = 'none'
            elif top!=symbol: why = 'changed'
            elif expires+96>=horizon: why = 'boundary'
            else: why = 'same'
            decision = dict(entry=at(entered),symbol=symbol,stake=size,decision=at(check),
                            latest_bar=at(check-1),due=at(expires),leader=top,observed=n,
                            reason=why,approved=int(why=='same'),effective=0,cash=cash)
            approval_log.append(decision)
        if not opening[check]:
            if renew: decision['disposition']='missing_review_hour'
            return check,'missing',None,rolls,approval_log,original
        if low[check]<=cost*.85:
            if renew: decision['disposition']='stop_before_due'
            return check,'stop',min(.85,opening[check]/cost),rolls,approval_log,original
        if not opening[expires]:
            if renew: decision['disposition']='missing_due'
            return expires,'missing',None,rolls,approval_log,original
        if not renew or why!='same':
            if renew: decision['disposition']='sold'
            return expires,'time',opening[expires]/cost,rolls,approval_log,original
        if not rolls:
            original = value(size,opening[expires]/cost,rate)['net']
        rolls += 1
        decision['effective']=1
        if low[expires]<=cost*.85:
            decision['disposition']='stop_at_due'
            return expires,'stop',min(.85,opening[expires]/cost),rolls,approval_log,original
        decision['disposition']='continued'
        cursor,expires = expires+1,expires+96

def concentration(events, field, net):
    pieces = Counter()
    for t in events:
        if field=='asset': key = t['symbol']
        elif field=='month': key = datetime.fromtimestamp(t['exit'],UTC).strftime('%Y-%m')
        else: key = str(t['exit'])
        pieces[key] += t['net']
    best, name = max([(0,'')]+[(val,k) for k,val in pieces.items() if val>0])
    pool = sum((+pieces).values())
    return {field+'_name':name, field+'_amount':best, field+'_positive':pool,
            field+'_share_positive':round(best/pool,9) if pool else None,
            field+'_share_net':round(best/net,9) if net and net>0 else None,
            'without_'+field: net-best if net is not None else None}

def account(bars, features, start, end, rate, renew=True, omit=''):
    schedule = {t:grade(scores,omit) for t,scores in features.items() if start<=t<end}
    cash = peak = CAPITAL
    draw = 0
    fee = RATES[rate][1]
    sales,votes = [],[]
    first = None
    counters = Counter()
    last = start-1
    previous = -1
    unpriced = dict(unpriced_at=None,open_entry=None,open_symbol='',open_stake=None,
                    open_extensions=None)
    for t in range(start,end,6):
        if unpriced['unpriced_at'] is not None and t>last:
            break
        n, pick = schedule[t]
        counters['reviews']+=1
        counters['missing_histories']+=len(bars)-bool(omit)-n
        if n<4: counters['no_quorum']+=1
        elif not pick: counters['no_pick']+=1
        elif t<=last: counters['busy']+=1
        elif end-t<=97: counters['too_late']+=1
        elif not ticket(cash,rate): counters['too_small']+=1
        elif not bars[pick][0][t+1]: counters['missed_entry']+=1
        else:
            stake = ticket(cash,rate)
            start_of_trade = t+1
            first = first or (pick,start_of_trade,stake)
            cash -= stake+fee
            last,reason,ratio,count,log,original = trace(bars,schedule,end,pick,start_of_trade,
                                                        stake,rate,renew,cash)
            votes.extend(log)
            if reason=='missing':
                unpriced.update(unpriced_at=at(last),open_entry=at(start_of_trade),open_symbol=pick,
                                open_stake=stake,open_extensions=count)
                continue
            proceeds = value(stake,ratio,rate)
            cash += proceeds['received']
            peak = max(peak,cash)
            draw = max(draw,peak-cash)
            if t-168>previous:
                counters['disjoint']+=1
                previous = last
            if reason=='stop':
                counters['stops']+=1
                counters['worse_gaps']+=bars[pick][0][last]<.85*bars[pick][0][start_of_trade]
            sales.append(dict(decision=at(t),symbol=pick,entry=at(start_of_trade),exit=at(last),
                              reason=reason,stake=stake,ratio=round(ratio,12),cash=cash,
                              duration=last-start_of_trade,extensions=count,original_net=original,
                              extension_delta=None if not count else proceeds['net']-original,**proceeds))
    closed = sum(t['net'] for t in sales)
    failed = unpriced['unpriced_at'] is not None
    net = None if failed else closed
    ensure(CAPITAL+closed-(unpriced['open_stake']+fee if failed else 0)==cash,'cash drift')
    names = ('reviews','missing_histories','no_quorum','no_pick','busy','too_late','too_small',
             'missed_entry','stops','worse_gaps','disjoint')
    summary = {name:counters[name] for name in names}
    summary['signals'] = counters['reviews']-counters['no_quorum']-counters['no_pick']
    summary['entries'] = len(sales)+int(failed)
    ensure(summary['signals']==sum(counters[k] for k in ('busy','too_late','too_small','missed_entry'))
           + summary['entries'],'signal drift')
    rolled = [ev for ev in sales if ev['extensions']]
    summary.update(**unpriced, sales=len(sales),wins=sum(x['net']>0 for x in sales),
                   symbols=len({x['symbol'] for x in sales}),cash=cash,draw=draw,net=net,
                   closed_net=closed,renewal_reviews=len(votes),
                   approvals=sum(x['approved'] for x in votes),extensions=sum(x['effective'] for x in votes),
                   extended_sales=len(rolled),extended_wins=sum(x['net']>0 for x in rolled),
                   extended_better=sum(x['extension_delta']>0 for x in rolled),
                   extension_delta=None if failed else sum(x['extension_delta'] for x in rolled),
                   max_extensions=max((x['extensions'] for x in sales),default=0),
                   closed_hours=sum(x['duration'] for x in sales),
                   max_hours=max((x['duration'] for x in sales),default=0),
                   close_100=sales[99]['exit'] if len(sales)>=100 else None,
                   renewals_to_100=sum(x['extensions'] for x in sales[:100]) if len(sales)>=100 else None)
    for x in ('paid','received','raw','friction'):
        summary[x] = sum(t[x] for t in sales)
    for field in ('sale','month','asset'):
        summary.update(concentration(sales,field,net))
    return summary,sales,votes,first

