"""Offline attribution identity. Accept only typed, already-published public summaries."""
from dataclasses import dataclass
from fractions import Fraction as F
from collections import Counter
from itertools import product
from math import floor

C0=7667100
N0=10000000
FEE=50000
MIN=420000
LIMIT=820000
ORIGINAL=723662
BASIS={'existing':0,'target':767350,'two':1521825}
ASSETS=('JUP','RAY','PYTH')
STYLES=('direct','bridge')
ROLES=tuple(product(ASSETS,STYLES,('reuse','open')))
TERMS=tuple(product(ASSETS,STYLES,tuple(BASIS)))

def require(rule,why):
    if not rule:raise ValueError(why)

def sign(v):
    return int(v>0)-int(v<0)

def cents(v):
    require(v>=0,'only positive total balances displayed')
    return floor((v+5000)/10000)

def whole(v):
    return type(v)is int and v>0

def amount(p,deposit):
    """p is exact USD per SOL. All accounting amounts below are micro-USDC."""
    require(type(p)is F and p>0,'opening price')
    require(type(deposit)is int and deposit in BASIS.values(),'unsupported case')
    return min(ORIGINAL,floor(LIMIT-(deposit+FEE)*p/1000))

@dataclass(frozen=True)
class Terms:
    size:int|None
    acquired:int|None
    sale:int|None
    entry_net:F|None

    def __post_init__(self):
        for n in (self.size,self.acquired,self.sale):
            require(n is None or whole(n),'amount must be positive integer or missing')
        require(self.sale is None or self.acquired is not None,'sale without lot')
        require(self.acquired is None or self.size is not None,'lot without principal')
        require(self.entry_net is None or (type(self.entry_net)is F and self.sale is not None),'net without sale')

@dataclass(frozen=True)
class Balance:
    cash:int=C0
    native:int=N0
    locked:int=0
    charged:int=0

    def mark(self,p):
        return self.cash+self.native*p/1000

    def __post_init__(self):
        require(type(self.cash)is int and self.cash>=0 and type(self.native)is int and self.native>=0,'balance')
        require(type(self.locked)is int and self.locked in BASIS.values(),'deposit')
        require(type(self.charged)is int and self.charged in range(0,8),'fees')
        require(self.native+self.locked+2*FEE*self.charged==N0,'network roll-forward')

def admission(balance,p,deposit):
    size=amount(p,deposit)
    cap=min(F(LIMIT),balance.mark(p)/10)
    reasons=[]
    if MIN+(5000000+FEE)*p/1000>cap:reasons.append('opening reserve')
    if size<MIN:reasons.append('entry minimum')
    elif size+(deposit+FEE)*p/1000>cap:reasons.append('entry cap')
    if balance.cash<size:reasons.append('cash')
    if balance.native-deposit-FEE<1150000:reasons.append('native')
    return size,cap,reasons

@dataclass(frozen=True)
class Window:
    index:int
    opening:F|None
    ending:F|None
    start_time:int|None
    end_time:int|None
    start_slot:int|None
    end_slot:int|None
    rows:dict

    def __post_init__(self):
        require(type(self.index)is int and 3<=self.index<=9,'window')
        require(all(y is None or type(y)is F for y in (self.opening,self.ending)),'price type')
        require(all(y is None or type(y)is int for y in
           (self.start_time,self.end_time,self.start_slot,self.end_slot)),'time or bank type')
        require(set(self.rows)==set(TERMS)and all(type(t)is Terms for t in self.rows.values()),'receipt grid')

    def omission(self,previous):
        if not all(x is not None and x>0 for x in (self.opening,self.ending)):
            return 'marks'
        if not all(whole(x)for x in (self.start_time,self.end_time,self.start_slot,self.end_slot)):
            return 'clocks or banks'
        if self.end_slot<=self.start_slot or not 900<=self.end_time-self.start_time<=1140:
            return 'clock or slot interval'
        if previous is not None:
            if previous.end_slot is not None and previous.end_slot>=self.start_slot:return 'slot chronology'
            if previous.end_time is not None and previous.end_time>=self.start_time:return 'clock chronology'
        return None

def scenario(role,prior):
    _,style,kind=role
    if kind=='reuse' or prior.locked:return 'existing'
    return 'target'if style=='direct'else 'two'

def single(role,balance,window,previous=None):
    """Compute one transition. A missing end prevents even a rejection from being scored."""
    asset,style,_=role
    require(role in ROLES and type(balance)is Balance and type(window)is Window,'lane')
    case=scenario(role,balance)
    out=dict(index=window.index,account=case,status='unknown')
    why=window.omission(previous)
    if why:
        return dict(out,reason=why),None
    p,q=window.opening,window.ending
    D=BASIS[case]
    P,cap,reasons=admission(balance,p,D)
    out.update(cap=cap)
    if reasons:
        end=balance
        position=F(0)
        drift=F(0)
        out.update(status='rejected',reasons=reasons)
    else:
        leg=window.rows[asset,style,case]
        require(leg.size==P,'principal mismatch')
        if leg.sale is None:
            return dict(out,reason='unpriced sale'if leg.acquired else 'unpriced purchase'),None
        gross=leg.sale-P
        position=gross-(2*FEE+D)*q/1000
        drift=(FEE+D)*(p-q)/1000
        posted=gross-((FEE+D)*p+FEE*q)/1000
        require(leg.entry_net==posted and position-posted==drift,'entry comparison')
        end=Balance(balance.cash+gross,balance.native-2*FEE-D,balance.locked+D,balance.charged+1)
        out.update(status='priced',principal=P,received=leg.sale,adjustment=drift,
                   new_withheld_at_end=D*q/1000,recorded=posted)
    idle=balance.native*(q-p)/1000
    initial=balance.mark(p)
    terminal=end.mark(q)
    active=terminal-initial
    require(active==idle+position,'period identity')
    require(terminal-balance.mark(q)==position,'counterfactual identity')
    opening=cents(initial)
    closing=cents(terminal)
    out.update(initial=initial,terminal=terminal,local_idle=idle,local_active=active,
               local_contribution=position,sign_flip=sign(active)!=sign(position),
               idle_terminal=balance.mark(q),opening_cents=opening,closing_cents=closing,
               displayed_delta_cents=closing-opening,withheld_at_end=end.locked*q/1000)
    return out,end

def chain(role,windows):
    periods=[]
    balance=Balance()
    previous=None
    first=None
    terminal=None
    delta=F(0)
    counterfactual=F(0)
    prior_contribution=F(0)
    missing=None
    for w in windows:
        row,updated=single(role,balance,w,previous)
        periods.append(row)
        if updated is None:
            missing=w.index
            break
        p,q=w.opening,w.ending
        if first is None:first=p
        prev=previous.ending if previous else p
        gap=balance.native*(p-prev)/1000
        delta+=gap+row['local_active']
        counterfactual+=N0*(q-prev)/1000
        gross=updated.cash-C0
        contribution=gross-(N0-updated.native)*q/1000
        held=updated.locked*q/1000
        friction=2*FEE*updated.charged*q/1000
        prior_shift=(N0-balance.native)*(q-prev)/1000
        initial_value=Balance().mark(first)
        final_idle=Balance().mark(q)
        terminal_value=updated.mark(q)
        require(contribution==prior_contribution+row['local_contribution']-prior_shift,'gap drift')
        require(contribution+held==gross-friction,'withheld balance')
        require(delta==terminal_value-initial_value==counterfactual+contribution,'liquid chain')
        require(counterfactual==final_idle-initial_value,'idle chain')
        require(contribution==terminal_value-final_idle,'relative change')
        terminal=dict(through=w.index,cash=updated.cash,native=updated.native,held_units=updated.locked,
             charged=updated.charged,withheld_value=held,liquid=terminal_value,idle=final_idle,change=delta,
             idle_change=counterfactual,contribution=contribution,credited_sensitivity=held+contribution,
             first_cents=cents(initial_value),end_cents=cents(terminal_value),
             discrepancy=sign(delta)!=sign(contribution))
        row.update(gap=gap,prior_cost_revaluation=prior_shift,cumulative=terminal)
        previous=w
        balance=updated
        prior_contribution=contribution
    complete=missing is None and previous is not None and previous.index==9
    return dict(complete=complete,failed_at=missing,periods=periods,last_resolved=terminal,
            full_result=terminal if complete else None)

def evaluate(windows):
    windows=tuple(windows)
    require(0<len(windows)<=7 and [v.index for v in windows]==list(range(3,3+len(windows))),'ordered release')
    results={}
    total=Counter()
    sign_count=0
    for role in ROLES:
        resets=[]
        for i,w in enumerate(windows):
            res,_=single(role,Balance(),w,windows[i-1]if i else None)
            resets.append(res)
            total[res['status']]+=1
            if res['status']=='priced':
                sign_count+=res['sign_flip']
        counts=Counter(v['status']for v in resets)
        paths=chain(role,windows)
        results['/'.join(role)]=dict(reset_counts=dict(counts),reset=resets,carry=paths)
    require(sum(total.values())==len(windows)*12,'reset scope')
    return dict(first=3,through=windows[-1].index,scheduled_resets=84,released_resets=sum(total.values()),
        reset_counts=dict(total),priced_sign_changes=sign_count,
        complete_chains=sum(r['carry']['complete']for r in results.values()),results=results)
