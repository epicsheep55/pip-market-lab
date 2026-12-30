"""PIP-58. Offline deterministic reconstruction from two starting CSVs."""
from array import array
from bisect import bisect_right
from collections import Counter
from datetime import UTC,datetime
from functools import lru_cache
from typing import NamedTuple
import csv, hashlib, math
from seal import LAB,NAMES,PERIODS,PRIMARY,SETUP,check,signature

SEED=8_000_000
HOUR=3600
ORIGIN=1704067200  # 2024-01-01T00:00 UTC
EPOCH_END=1796083200  # 2026-12-01T00:00 UTC
N=(EPOCH_END-ORIGIN)//HOUR
DELAY=1
MAXIMUM=620000
MINIMUM=420000
UNIT=10000

def utc(i):
    return ORIGIN+i*HOUR

@lru_cache(None)
def month(i):
    return datetime.fromtimestamp(utc(i),UTC).strftime('%Y-%m')

def instant(d):
    return (int(datetime.fromisoformat(d+'-01T00:00:00+00:00').timestamp())-ORIGIN)//HOUR

def size(cash,f,d):
    units=(min(820000,cash//10)-2*f-d)//UNIT
    return min(MAXIMUM,UNIT*units) if units>=42 else 0

def bound(cash,f,d,stake,n):
    intercept=cash+2*n*f
    return min((820000-stake-d)//2,(intercept-10*(stake+d))//(20+2*n))

def price(stake,ratio,rate):
    bp,flat,extra=rate
    pre=int(stake*ratio)-stake
    paid=stake+flat
    received=int(stake*((10000-bp)/10000)**2*ratio*((10000-extra)/10000))-flat
    return pre,paid,received

class Series:
    def __init__(self,hours):
        self.open=array('d',[0])*hours
        self.low=array('d',[0])*hours
        self.close=array('d',[0])*hours

class Market:
    def __init__(self,group):
        self.group=group
        self.names=NAMES[group]
        self.tape={s:Series(N) for s in self.names}
        p=LAB/'sectors'/(group+'.csv')
        check(signature(p)==PRIMARY['sectors/'+group+'.csv'],'input hash')
        prior=('',-1)
        self.rows=0
        with p.open(encoding='ascii',newline='') as stream:
            reader=csv.reader(stream,strict=True)
            check(next(reader)==['symbol','utc','open','high','low','close'],'header')
            for symbol,txt,o,h,l,c in reader:
                i,rem=divmod(int(txt)-ORIGIN,HOUR)
                check(not rem and 0<=i<N and (symbol,i)>prior,'chronology')
                prior=symbol,i
                a,b,m,z=map(float,(o,h,l,c))
                check(0<m<=min(a,z)<=max(a,z)<=b and math.isfinite(b),'OHLC')
                s=self.tape[symbol]
                s.open[i],s.low[i],s.close[i]=a,m,z
                self.rows+=1
        self.reviews={}
        for i in range(instant('2024-02'),N,6):
            active=[]
            ranked=[]
            for symbol in self.names:
                block=self.tape[symbol].close[i-168:i]
                if 0.0 in block: continue
                active.append(symbol)
                week=block[-1]/block[0]-1
                recent=block[-1]/block[-73]-1
                if min(week,recent)>0:
                    ranked.append((-(week+recent/2),symbol))
            self.reviews[i]=tuple(active),tuple(s for k,s in sorted(ranked))

    def choices(self,omit):
        return {i:(next((sym for sym in ranked if sym!=omit),'') if len(active)-(omit in active)>=4 else '')
                for i,(active,ranked) in self.reviews.items()}

class Exit(NamedTuple):
    i:int
    reason:str
    ratio:float
    extensions:int

def sell(series,leaders,symbol,buy,stop):
    entry=series.open[buy]
    due=buy+96
    check(entry>0 and due<stop,'invalid entry')
    extensions=0
    now=buy
    while now<stop:
        quote=series.open[now]
        if quote<=0:
            return Exit(now,'unpriced',0.,extensions)
        if now==due:
            if due+96>=stop or leaders[now-1]!=symbol:
                return Exit(now,'time',quote/entry,extensions)
            due+=96
            extensions+=1
        if series.low[now]<=.85*entry:
            return Exit(now,'stop',min(.85,quote/entry),extensions)
        now+=1
    raise ValueError('unresolved at end')

class Window:
    """Keep pre-entry signals separate from settlement and rerun sizing per account."""
    def __init__(self,market,btc,window,omitted):
        self.market=market
        self.btc=btc
        self.window=window
        self.omitted=omitted
        self.start,self.stop=map(instant,PERIODS[window])
        self.leaders=market.choices(omitted)
        self.times=[i for i in range(self.start,self.stop,6) if self.leaders[i]]
        self.cache={}
        self.references={}

    def close(self,buy,symbol):
        if buy not in self.cache:
            self.cache[buy]=sell(self.market.tape[symbol],self.leaders,symbol,buy,self.stop)
        return self.cache[buy]

    def hold(self,symbol,buy,rate,d):
        check(size(SEED,rate[1],d)==MAXIMUM,'passive ticket cap')
        if not symbol: return None
        if (symbol,buy) not in self.references:
            series=self.btc if symbol=='BTCUSDT' else self.market.tape[symbol]
            opening=series.open[buy:self.stop]
            self.references[symbol,buy]=None if 0 in opening else opening[-1]/opening[0]
        ratio=self.references[symbol,buy]
        if ratio is None: return None
        _,pay,recover=price(MAXIMUM,ratio,rate)
        return recover-pay-d

def account(w,rate,setup,callback=None):
    bp,flat,extra=rate
    lock=SETUP[setup]
    cash=peak=SEED
    spent=received=draw=gross=closed_deposit=paid_deposit=0
    exits=extensions=stops=too_small=missed=reduced=0
    skipped_late=skipped_busy=0
    min_ticket=MAXIMUM+1
    by_asset,by_month=Counter(),Counter()
    winner=0
    first=''
    first_hour=None
    digest=hashlib.sha256()
    funded=set()
    minimum_ceiling=10**10
    first_gap=None
    open_symbol=''
    open_principal=0
    open_cost=0
    k=0
    while k<len(w.times):
        decision=w.times[k]
        k+=1
        entry=decision+DELAY
        if entry+96>=w.stop:
            skipped_late+=1
            continue
        symbol=w.leaders[decision]
        setup_debit=0 if symbol in funded else lock
        principal=size(cash,flat,setup_debit)
        if not principal:
            too_small+=1
            continue
        if w.market.tape[symbol].open[entry]<=0:
            missed+=1
            continue
        check(principal+2*flat+setup_debit<=min(cash//10,820000) and MINIMUM<=principal<=MAXIMUM,'budget')
        minimum_ceiling=min(minimum_ceiling,bound(cash,flat,setup_debit,principal,exits))
        check(minimum_ceiling>=flat,'invalid certificate')
        if not first: first,first_hour=symbol,entry
        funded.add(symbol)
        paid_deposit+=setup_debit
        start_cash=cash
        cash-=principal+flat+setup_debit
        result=w.close(entry,symbol)
        if result.reason=='unpriced':
            first_gap=utc(result.i)
            open_symbol=symbol
            open_principal=principal
            open_cost=flat
            break
        gross_change,opening,recovery=price(principal,result.ratio,rate)
        delta=recovery-opening-setup_debit
        gross+=gross_change
        cash+=recovery
        check(cash==start_cash+delta,'cash carry')
        closed_deposit+=setup_debit
        spent+=opening
        received+=recovery
        peak=max(cash,peak)
        draw=max(draw,peak-cash)
        by_asset[symbol]+=delta
        by_month[month(result.i)]+=delta
        winner=max(winner,delta)
        min_ticket=min(min_ticket,principal)
        reduced+=principal<MAXIMUM
        exits+=1
        stops+=result.reason=='stop'
        extensions+=result.extensions
        digit=f'{symbol},{utc(entry)},{utc(result.i)},{principal},{delta},{cash}\n'.encode('ascii')
        digest.update(digit)
        if callback:
            callback(dict(symbol=symbol,decision=utc(decision),entry=utc(entry),exit=utc(result.i),reason=result.reason,
                          extensions=result.extensions,stake=principal,prior_cash=start_cash,paid=opening,received=recovery,
                          raw=gross_change,friction=gross_change-recovery+opening,deposit=setup_debit,net=delta,cash=cash))
        free=bisect_right(w.times,result.i,lo=k)
        skipped_busy+=free-k
        k=free
    closed=received-spent-closed_deposit
    check(SEED+received-spent-paid_deposit-open_principal-open_cost==cash,'cash reconciliation')
    check(sum(by_asset.values())==sum(by_month.values())==closed,'closed proceeds')
    complete=first_gap is None
    if complete:
        check(len(w.times)==skipped_busy+skipped_late+too_small+missed+exits,'leader accounting')
    best_asset,asset=max([(n,s) for s,n in by_asset.items()]+[(0,'')])
    best_month,best_date=max([(n,s) for s,n in by_month.items()]+[(0,'')])
    return dict(group=w.market.group,window=w.window,setup=setup,bp=bp,flat=flat,sale_bp=extra,omitted=w.omitted,
                sales=exits,extensions=extensions,stops=stops,too_small=too_small,missed_entry=missed,raw=gross,
                friction=gross-(received-spent),trade_net=received-spent,deposit=paid_deposit,net=closed if complete else None,
                cash=cash,draw=draw,without_sale=closed-winner if complete else None,
                without_month=closed-best_month if complete else None,without_asset=closed-best_asset if complete else None,
                first_symbol=first,hold_first=w.hold(first,first_hour,rate,lock),
                hold_btc=w.hold('BTCUSDT',w.start+1,rate,lock),minimum_stake=min_ticket if exits else None,
                reduced=reduced,sale_digest=digest.hexdigest(),paid=spent,received=received,closed_after_setup=closed,
                closed_deposit=closed_deposit,asset=asset if best_asset>0 else '',best_month=best_date if best_month>0 else '',
                gap=first_gap,open_symbol=open_symbol,open_principal=open_principal,open_entry_fee=open_cost,
                busy=skipped_busy,late=skipped_late,cap_ceiling=minimum_ceiling)


def summarize_ranges(ranges):
    spans=[]
    for lo,hi in sorted(ranges):
        check(lo<=hi,'negative interval')
        if spans and lo==spans[-1][1]+1:
            spans[-1][1]=hi
        else: spans.append([lo,hi])
    return spans

def winning_ranges(net,controls,n,left,right):
    if net is None or any(h is None for h in controls): return None
    tests=[(net,-2*n)] if not controls else [(net-h,-2*(n-1)) for h in controls]
    low,high=left,right
    for intercept,slope in tests:
        if slope<0: high=min(high,left+(intercept-1)//(-slope))
        elif slope>0: low=max(low,left+(-intercept)//slope+1)
        elif intercept<=0: return []
    return [[low,high]] if high>=low else []

def interval_proof(w,setup,bp):
    check(not w.omitted and w.market.group=='next','boundary scope')
    def solve(f): return account(w,(bp,f,0),setup)
    start=0
    limit=3100
    witnesses=[]
    sweeps={k:[] for k in ('cash','btc','first','joint')}
    unknown=[]
    while start<=limit:
        base=solve(start)
        finish=min(base['cap_ceiling'],limit)
        check(finish>=start,'overlapping or reversed interval')
        rhs=base if finish==start else solve(finish)
        for k in ('sales','extensions','stops','minimum_stake','reduced','raw','deposit','first_symbol',
                  'cap_ceiling','gap','open_symbol','open_principal','too_small'):
            check(rhs[k]==base[k],f'change inside fixed path {k}')
        for k,count in [('net',base['sales']),('hold_btc',1),('hold_first',1)]:
            check((rhs[k] is None and base[k] is None) or rhs[k]==base[k]-2*count*(finish-start),'slope '+k)
        cash=winning_ranges(base['net'],[],base['sales'],start,finish)
        btc=winning_ranges(base['net'],[base['hold_btc']],base['sales'],start,finish)
        hold=winning_ranges(base['net'],[base['hold_first']],base['sales'],start,finish)
        if None in (cash,btc,hold):
            unknown.append([start,finish])
            joint=None
        elif not all((cash,btc,hold)):
            joint=[]
        else:
            left=max(cash[0][0],btc[0][0],hold[0][0])
            right=min(cash[0][1],btc[0][1],hold[0][1])
            joint=[[left,right]] if left<=right else []
        for key,vals in zip(sweeps,(cash,btc,hold,joint)):
            if vals: sweeps[key].extend(vals)
        witnesses.append(dict(window=w.window,setup=setup,bp=bp,lo=start,hi=finish,
                              sales=base['sales'],gross=base['raw'],deposit=base['deposit'],reduced=base['reduced'],
                              min_stake=base['minimum_stake'],net_lo=base['net'],net_hi=rhs['net'],
                              btc_lo=base['hold_btc'],btc_hi=rhs['hold_btc'],first_lo=base['hold_first'],first_hi=rhs['hold_first']))
        start=finish+1
    win={k:summarize_ranges(vals) for k,vals in sweeps.items()}
    pins={0,limit}
    for vals in win.values():
        for lo,hi in vals:
            pins.update([lo-1,lo,hi,hi+1])
    checks=[]
    for f in sorted(x for x in pins if 0<=x<=limit):
        v=solve(f)
        n=v['net']
        beats={k:n is not None and h is not None and n>h for k,h in [('cash',0),('btc',v['hold_btc']),('first',v['hold_first'])]}
        beats['joint']=all(beats.values())
        check(all(ok==any(a<=f<=b for a,b in win[k]) for k,ok in beats.items()),'failed neighboring check')
        checks.append({k:v[k] for k in ('flat','net','sales','hold_btc','hold_first','reduced','minimum_stake')})
    return witnesses,dict(group='next',window=w.window,setup=setup,bp=bp,segments=len(witnesses),
                           positive_ranges=win,unpriced=summarize_ranges(unknown),checks=checks)

