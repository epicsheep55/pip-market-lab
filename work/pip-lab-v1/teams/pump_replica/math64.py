"""Alternative implementation of the frozen rational order and event checks."""
from dataclasses import dataclass
from fractions import Fraction
from math import ceil,floor
from lock import check

PAR = 10000
BALANCE = 8_000_000
MAXIMUM = 800_000
INTERVALS = ((0,50_000),(75,50_000),(150,100_000))
ORDERS = (620_000,420_000)


@dataclass(frozen=True,slots=True)
class State:
    x: int
    physical: int
    virtual: int
    rates: tuple

    @property
    def y(self):
        return self.physical+self.virtual


@dataclass(frozen=True,slots=True)
class Reference:
    reason: str = 'no_reference'
    state: State | None = None


def vector(d):
    return d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps


def charges(gross,rates):
    return tuple(ceil(Fraction(gross*rate,PAR)) for rate in rates)


def exact_spend(total,rates):
    provisional = floor(Fraction(total*PAR,PAR+sum(rates)))
    fees = charges(provisional,rates)
    effective = min(provisional,total-sum(fees))
    return provisional,fees,effective


def validate(t,d):
    if t.multi_hop or d.instruction=='multi_hop_swap':
        return 'routed'
    if min(d.token_amount_exact,d.quote_amount_exact,d.user_quote_amount,d.quote_with_lp_fee)<=0:
        return 'nonpositive'
    rates = vector(d)
    paid = d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback
    check(all(type(k) is int and k>=0 for k in (*rates,*paid)), 'fee type or sign')
    buy = t.side=='buy'
    sign = 1 if buy else -1
    if buy and d.instruction in ('buy_exact_quote_in','buy_exact_quote_in_v2'):
        total = d.quote_amount_exact
        _,expected,gross = exact_spend(total,rates)
        if expected!=paid:
            return 'component'
        if d.user_quote_amount!=gross or total!=gross+sum(paid):
            return 'total'
    else:
        check((buy and d.instruction in ('buy','buy_v2')) or
              (t.side=='sell' and d.instruction in ('sell','sell_v2')), 'unsupported instruction')
        gross = d.quote_amount_exact
        if charges(gross,rates)!=paid:
            return 'component'
        if d.user_quote_amount!=gross+sign*sum(paid):
            return 'total'
    if d.quote_with_lp_fee!=gross+sign*paid[0]:
        return 'lp'
    return ''


def reference(before,now):
    if before is None:
        return Reference('no_prior')
    old,d = before
    event,n = now
    if (old.slot,old.idx)==(event.slot,event.idx):
        return Reference('same_transaction')
    check((old.slot,old.idx)<(event.slot,event.idx),'predecessor chronology')
    for t,row,label in ((old,d,'prior_'),(event,n,'current_')):
        why = validate(t,row)
        if why:
            return Reference(label+why)
    if vector(d)!=vector(n):
        return Reference('rate_change')
    direction = 1 if old.side=='buy' else -1
    if d.r1_exact-direction*d.token_amount_exact!=n.r1_exact:
        return Reference('token_gap')
    if d.r2_exact+d.r3_exact+direction*d.quote_with_lp_fee!=n.r2_exact+n.r3_exact:
        return Reference('quote_gap')
    return Reference('usable',State(n.r1_exact,n.r2_exact,n.r3_exact,vector(d)))


def acquire(state,total):
    q,fees,g = exact_spend(total,state.rates)
    diag = dict(input_lamports=total,provisional=q,pool_fees_in=sum(fees),
                effective=g,remainder=total-g-sum(fees),curve_input=g-1)
    if g<=1:
        return 'entry_nonpositive',diag
    lot = floor(Fraction(state.x*(g-1),state.y+g-1))
    diag['lot'] = lot
    if lot<=0:
        return 'entry_nonpositive',diag
    if 100*lot*state.y<99*(g-1)*state.x:
        return 'entry_impact',diag
    return 'acquired',diag


def return_lot(state,lot):
    gross = floor(Fraction(state.y*lot,state.x+lot))
    fees = charges(gross,state.rates)
    net = gross-sum(fees)
    diag = dict(sold_lot=lot,gross_out=gross,pool_fees_out=sum(fees),
                quote_draw=gross-fees[0],net_lamports=net)
    if net<=0:
        return 'exit_nonpositive',diag
    if gross-fees[0]>state.physical:
        return 'exit_liquidity',diag
    if 100*gross*state.x<99*lot*state.y:
        return 'exit_impact',diag
    return 'returned',diag


@dataclass(frozen=True,slots=True)
class Assumptions:
    ticket: int
    bps: int
    network: int
    buy: Fraction
    sell: Fraction

    @property
    def retention(self):
        return Fraction(PAR-self.bps,PAR)

    def incoming(self):
        return floor(self.ticket*1000*self.retention/self.buy)

    def convert(self,lamports):
        return floor(lamports*self.sell*self.retention/1000)

    def passive(self):
        lot = floor(self.ticket*1000/self.buy)
        proceeds = floor(lot*self.sell/1000)
        return dict(lamports=lot,received=proceeds,net=proceeds-self.ticket,
                    cash=BALANCE+proceeds-self.ticket)

    def charges(self,mode,flag):
        costs = (767350 if flag else 754475,754475)[:mode]
        setup = sum(ceil(v*self.buy/1000) for v in costs)
        buy_fee,sell_fee = [ceil(self.network*m/1000) for m in (self.buy,self.sell)]
        budget = self.ticket+setup+2*buy_fee
        return dict(network_in=buy_fee,network_out=sell_fee,deposit=setup,budget=budget,
                    budget_fits=budget<=MAXIMUM)


def trade(params,buy,sell):
    if not buy.state:
        return dict(phase='unavailable',reason='entry_'+buy.reason)
    status,d = acquire(buy.state,params.incoming())
    if status!='acquired':
        return dict(phase='unavailable',reason=status,**d)
    if not sell.state:
        return dict(phase='unsold',reason='exit_'+sell.reason,**d)
    status,s = return_lot(sell.state,d['lot'])
    check(s['sold_lot']==d['lot'],'quantity mismatch')
    if status!='returned':
        return dict(phase='unsold',reason=status,**d,**s)
    return dict(phase='priced',reason='priced',received=params.convert(s['net_lamports']),**d,**s)


def fund(params,trade,charges):
    phase = trade['phase']
    if phase!='unavailable' and not charges['budget_fits']:
        phase = 'blocked'
    out = dict(outcome=phase,reason='budget' if phase=='blocked' else trade['reason'],**charges)
    if phase in ('unavailable','blocked'):
        return out
    loss = -params.ticket-charges['network_in']-charges['network_out']
    out['paid'] = params.ticket+charges['network_in']+charges['deposit']
    out['cash_after_purchase'] = BALANCE-out['paid']
    if phase=='unsold':
        out.update(loss_before_setup=loss,loss_spendable=loss-charges['deposit'])
        return out
    recovery = trade['received']-charges['network_out']
    economic = trade['received']+loss
    spendable = economic-charges['deposit']
    check(recovery-out['paid']==spendable,'cash reconciliation')
    out.update(returned_after_network=recovery,economic=economic,spendable=spendable,
               ending_cash=BALANCE+spendable)
    return out
