"""Independent OHLC timing and integer accounting. No data or service reader."""
from collections import Counter,namedtuple
from datetime import datetime,timezone
from itertools import product


def utc(y,m):
    return int(datetime(y,m,1,tzinfo=timezone.utc).timestamp())


H=3600
DELAY=H
LIFE=48*H
PERIOD=6*H
WARM,BEGIN,SPLIT,END=(utc(*ym) for ym in ((2024,3),(2024,4),(2025,8),(2026,12)))
WINDOWS=dict(continuous=(BEGIN,END),first=(BEGIN,SPLIT),second=(SPLIT,END))
NAMES=('JUPUSDT','PYTHUSDT','RAYUSDT')
ROSTERS={'all':NAMES,**{'minus_'+n:tuple(k for k in NAMES if k!=n) for n in NAMES}}
RULES=('recovery','continuation')
SCALE=10**11
MICRO=100000
START=8*SCALE
P=620000*MICRO
CAP=800000*MICRO
FEE=50000*6129
SETUP=754475*6129
Terms=namedtuple('Terms','bp fee deposit')
CASES=dict(standard=Terms(50,FEE,SETUP),free=Terms(0,0,0),
           existing=Terms(50,FEE,0),stress=Terms(150,FEE,SETUP))
Bar=namedtuple('Bar','open high low close')


def check(test,label):
    if not test:
        raise ValueError('PIP-96 '+label)


def gross(opened,price,terms):
    return MICRO*((620000*(10000-terms.bp)**2*price)//(10000**2*opened))


def eligibility(terms,fresh,cash):
    deposit=terms.deposit if fresh else 0
    charge=P+terms.fee+deposit
    reverse=gross(1,1,terms)
    checks=dict(cap=charge<=CAP,equity=10*charge<=cash,available=charge<=cash,
                floor95=100*(reverse-2*terms.fee)>=95*P,
                mark85=min(97*P,100*reverse)-100*terms.fee>85*charge)
    return deposit,charge,tuple(k for k,v in checks.items() if not v)


def signal(tape,d):
    """Read only D-25h through D-1h, with the rightmost bar as trigger."""
    trigger=tape.get(d-H)
    context=[tape.get(t) for t in range(d-25*H,d-H,H)]
    if trigger is None or None in context:
        return 'missing'
    low=min(b.low for b in context)
    high=max(b.high for b in context)
    if trigger.close>high:
        return 'continuation'
    if trigger.low<low and low<trigger.close<=high:
        return 'recovery'
    return 'neutral'


def schedule(tapes,start,end):
    return {d:{s:signal(tapes[s],d) for s in NAMES} for d in range(start,end,PERIOD)}


def empty(keys):
    return dict.fromkeys(keys,0)


class Ledger:
    def __init__(self,terms):
        self.terms=terms
        self.cash=START
        self.positions=[]
        self.owned=set()
        self.holding=None
        self.pending=None
        self.unpriced=None
        self.exit_low=None
        self.triggers=0
        self.gaps=0
        self.gates=empty(('tested','passed','blocked','missing_fill'))
        self.failures=empty(('cap','equity','available','floor95','mark85'))
        self.decisions=empty(('frozen','occupied','late','quiet','selected'))
        self.multiple=0
        self.ties_ignored=0
        self.closed_peak=START
        self.drawdown=0

    def decide(self,d,candidates,end,passive):
        check(self.pending is None,'pending overlap')
        if self.unpriced is not None:
            self.decisions['frozen']+=1
        elif self.holding is not None:
            self.decisions['occupied']+=1
        elif not passive and d+DELAY+LIFE>=end:
            self.decisions['late']+=1
        elif not candidates:
            self.decisions['quiet']+=1
        else:
            self.decisions['selected']+=1
            self.multiple+=len(candidates)>1
            self.ties_ignored+=len(candidates)-1
            symbol=candidates[0]
            dep,charge,failed=eligibility(self.terms,symbol not in self.owned,self.cash)
            self.gates['tested']+=1
            if failed:
                self.gates['blocked']+=1
                for rule in failed:
                    self.failures[rule]+=1
                if passive:
                    self.unpriced='entry_blocked'
            else:
                self.gates['passed']+=1
                self.pending=(d,symbol,dep,charge)

    def execute(self,t,tapes,end,passive):
        if self.unpriced is not None:
            return
        if self.pending is not None:
            d,symbol,dep,charge=self.pending
            if d+DELAY>t:
                return
            check(t==d+DELAY and self.holding is None,'scheduled fill')
            self.pending=None
            bar=tapes[symbol].get(t)
            if bar is None:
                self.gates['missing_fill']+=1
                if passive:
                    self.unpriced='entry_missing'
                return
            self.cash-=charge
            check(self.cash>=0,'unfunded')
            self.owned.add(symbol)
            self.holding=dict(symbol=symbol,decision=d,entry=t,entry_price=bar.open,debit=charge,deposit=dep,
                              exit=None,exit_price=None,gross=None,net=None,duration=None,reason=None)
            self.positions.append(self.holding)
        trade=self.holding
        if trade is None:
            return
        current=tapes[trade['symbol']].get(t)
        stopping=self.exit_low is not None
        due=stopping or t==(end-H if passive else trade['entry']+LIFE)
        if current is None:
            trade.update(reason='exit_missing' if due else 'held_missing',missing_at=t)
            self.unpriced='unresolved'
            return
        if due:
            px=current.open
            if stopping:
                self.gaps+=px<self.exit_low
                trade.update(trigger_low=self.exit_low,next_open=px)
                px=min(px,self.exit_low)
            received=gross(trade['entry_price'],px,self.terms)
            self.cash+=received-self.terms.fee
            trade.update(exit=t,exit_price=px,gross=received,net=received-self.terms.fee-trade['debit'],
                         duration=(t-trade['entry'])//H,reason='stop' if stopping else 'passive' if passive else 'time')
            self.closed_peak=max(self.closed_peak,self.cash)
            self.drawdown=max(self.drawdown,self.closed_peak-self.cash)
            self.holding=None
            self.exit_low=None
            return
        # No decisions use this hour's low until its completion at the next open.
        if not passive and 100*(gross(trade['entry_price'],current.low,self.terms)-self.terms.fee)<=85*trade['debit']:
            self.exit_low=current.low
            self.triggers+=1

    def report(self,roster):
        check(self.pending is None and (self.holding is None or self.unpriced=='unresolved'),'terminal state')
        entries=self.positions
        priced=[v for v in entries if v['exit'] is not None]
        n,m=len(entries),len(priced)
        fees=self.terms.fee*(n+m)
        deposits=sum(x['deposit'] for x in entries)
        sales=sum(x['gross'] for x in priced)
        earned=sum(x['net'] for x in priced)
        best=max([0]+[x['net'] for x in priced])
        edge=max([0]+[x['gross']-P for x in priced])
        stages=self.gates
        check(self.cash==START+sales-P*n-fees-deposits and
              self.cash==START+earned-(self.holding['debit'] if self.holding else 0),'reconciliation')
        check(stages['tested']==stages['passed']+stages['blocked']==self.decisions['selected']
              and stages['passed']==n+stages['missing_fill'],'gates')
        check(n-m==int(self.unpriced=='unresolved') and deposits==len(self.owned)*self.terms.deposit,'assets')
        durations=Counter(x['duration'] for x in priced)
        complete=self.unpriced is None
        return dict(status=self.unpriced or 'resolved',cash=self.cash,closing=self.cash if complete else None,
                    net=earned if complete else None,closed_change=earned,before_setup=earned+deposits if complete else None,
                    principal=n*P,fees=fees,deposits=deposits,sales=sales,bought=n,sold=m,
                    wins=sum(x['net']>0 for x in priced),flat=sum(x['net']==0 for x in priced),
                    stops=sum(x['reason']=='stop' for x in priced),stop_triggers=self.triggers,gaps_below_low=self.gaps,
                    duration_hours=sum(x['duration'] for x in priced),duration_histogram={str(k):v for k,v in durations.items()},
                    best_net=best,best_gross_edge=edge,without_best=earned-best if complete else None,
                    without_best_gross=earned-edge if complete else None,enough_sales=m>=100,
                    closed_drawdown=self.drawdown,decisions=self.decisions,funding_gates=stages,gate_failures=self.failures,
                    contested_choices=self.multiple,other_signals_not_selected=self.ties_ignored,
                    by_asset={k:dict(bought=sum(v['symbol']==k for v in entries),sold=sum(v['symbol']==k for v in priced),
                                     closed_change=sum(v['net'] for v in priced if v['symbol']==k)) for k in roster},
                    trades=entries)


def account(tapes,onsets,start,end,terms,roster,rule):
    passive=rule=='passive'
    check((passive and len(roster)==1) or rule in RULES,'rule')
    book=Ledger(terms)
    for t in range(start,end,H):
        if passive and t==start:
            book.decide(t,roster,end,True)
        elif not passive and t%PERIOD==0:
            signals=[asset for asset in roster if onsets[t][asset]==rule]
            book.decide(t,signals,end,False)
        if book.pending is not None or book.holding is not None:
            book.execute(t,tapes,end,passive)
    check(sum(book.decisions.values())==(1 if passive else len(onsets)),'clock inventory')
    return book.report(roster)


def criteria(accounts,passives):
    comparisons,omissions,concentration={},{},{}
    for case in ('standard','stress'):
        for window in WINDOWS:
            k=f'{window}/{case}'
            u=accounts[k+'/recovery/all']['net']
            v=[accounts[k+'/continuation/all']['net']]+[passives[k+'/'+s]['net'] for s in NAMES]
            comparisons[k]=u is not None and u>0 and all(x is not None and u>x for x in v)
        full=accounts[f'continuous/{case}/recovery/all']
        concentration[case]=all(full[k] is not None and full[k]>0 for k in ('without_best','without_best_gross'))
        for roster in ROSTERS:
            if roster=='all':
                continue
            x=accounts[f'continuous/{case}/recovery/{roster}']['net']
            omissions[case+'/'+roster]=x is not None and x>0
    floor=accounts['continuous/standard/recovery/all']['enough_sales']
    return dict(sales_floor=floor,comparisons=comparisons,omissions=omissions,concentration=concentration,
                favorable=floor and all(comparisons.values()) and all(omissions.values()) and all(concentration.values()))


def calculate(tapes):
    accounts,passives,coverage={},{},{}
    for key,(start,end) in WINDOWS.items():
        signals=schedule(tapes,start,end)
        details={}
        for symbol in NAMES:
            buckets=Counter(z[symbol] for z in signals.values())
            details[symbol]=dict(hours=(end-start)//H,available=sum(t in tapes[symbol] for t in range(start,end,H)),
                                 candidates={k:buckets[k] for k in (*RULES,'neutral','missing')})
        coverage[key]=dict(decision_times=len(signals),names=details)
        for case,terms in CASES.items():
            for rule,roster in product(RULES,ROSTERS):
                accounts[f'{key}/{case}/{rule}/{roster}']=account(tapes,signals,start,end,terms,ROSTERS[roster],rule)
            for symbol in NAMES:
                passives[f'{key}/{case}/{symbol}']=account(tapes,None,start,end,terms,(symbol,),'passive')
    check(len(accounts)==96 and len(passives)==36,'comparison matrix')
    return dict(scale=SCALE,initial=START,coverage=coverage,accounts=accounts,passives=passives,
                checks=criteria(accounts,passives))
