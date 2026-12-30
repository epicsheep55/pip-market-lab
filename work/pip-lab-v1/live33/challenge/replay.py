"""PIP-470 independent whole-hour ledger. Pure Python rational arithmetic, no I/O."""
from fractions import Fraction as Q
from math import floor, ceil
from collections import Counter

UP=Q(1001,1000)
DOWN=Q(999,1000)
STOP=Q(17,20)
ZERO=Q(0)

class Gap(ValueError):
    """Incomplete evidence, never a substitute transaction."""

def number(x):
    if isinstance(x,(bool,float)):
        raise Gap('expected an exact positive value')
    try:
        v=x if isinstance(x,Q) else Q(x)
    except (ArithmeticError,TypeError,ValueError) as exc:
        raise Gap('unreadable value') from exc
    if v<=0:
        raise Gap('nonpositive value')
    return v

def observed(tape,execution,symbol,h,column):
    try:
        return number(tape[execution,symbol,h][column])
    except (KeyError,Gap,TypeError) as exc:
        raise Gap(f'{execution}/{symbol}/{h}/{column}') from exc

def tradeable(rule,q,px):
    return (px>0 and rule['minimum']<=q<=rule['maximum'] and q%rule['step']==0
            and max(rule['quote_min'],rule['min_funds'])<=q*px<=rule['quote_max'])

def down(price,rule):
    return floor(price*DOWN/rule['tick'])*rule['tick']

def lot(reference,cap,fee,r):
    px=ceil(reference*UP/r['tick'])*r['tick']
    units=floor((cap-fee)/(px*r['step']*UP))*r['step']
    if units*px<Q(42,100) or not tradeable(r,units,px) or not tradeable(r,units,down(px*STOP,r)):
        return None
    debit=units*px*UP+fee
    assert 0<debit<=cap<debit+px*r['step']*UP
    return units,px,debit

def account(start,end,signal,execution,micro,schedule,tape,rules):
    """All times are integer UTC hours, deadline exclusive. Inputs must be lossless decimals."""
    assert start<end and micro in (0,200)
    fee=Q(micro,1000000)
    cash=Q(8)
    reviews,sold=[],[]
    pending=None
    problem=''
    frozen=ZERO
    rule_fields='minimum maximum step tick quote_min quote_max min_funds'.split()
    # The frozen records use strictly positive numeric bounds.
    specs={s:{k:Q(r[k]) for k in rule_fields} for s,r in rules.items()}
    for d in (*range(start,end,6),end):
        if pending is not None and pending['exit']<d:
            cash+=pending['credit']
            pending['settled']=cash
            sold.append(pending)
            pending=None
        if d==end:
            break
        sym,hold=schedule[d]
        assert (not sym and not hold) or (sym and hold in (24,72))
        row=dict(decision=d,symbol=sym,hours=hold)
        reviews.append(row)
        if not sym:
            row['status']='blank'
            continue
        if pending is not None:
            row['status']='busy'
            continue
        enter,expiry=d+1,d+1+hold
        if expiry>=end:
            row['status']='late'
            continue
        cap=min(Q(62,100),cash/10)
        spec=specs[sym]
        def at(h,column):
            return observed(tape,execution,sym,h,column)
        try:
            if lot(at(d-1,'close'),cap,fee,spec) is None:
                row['status']='close'
                continue
            raw=at(enter,'open')
            ticket=lot(raw,cap,fee,spec)
            if ticket is None:
                row['status']='open'
                continue
            q,buy,debit=ticket
            cash-=debit
            frozen=debit
            threshold=buy*STOP
            for t in range(enter,expiry):
                if at(t,'low')<=threshold:
                    base=min(at(t,'open'),threshold)
                    why='stop'
                    break
                if not tradeable(spec,q,down(at(t,'close'),spec)):
                    raise Gap('invalid interim sale')
            else:
                t=expiry
                base=at(t,'open')
                why='time'
            sell=down(base,spec)
            if not tradeable(spec,q,sell):
                raise Gap('invalid actual sale')
            credit=q*sell*DOWN-fee
            assert cash>=0 and credit>0 and credit-debit<=q*(base-raw)
            pending=dict(**row,entry=enter,exit=t,reason=why,units=q,buy=buy,sell=sell,
                         debit=debit,credit=credit,net=credit-debit,gross=q*(base-raw),cap=cap)
            frozen=ZERO
            row['status']='bought'
        except Gap as err:
            problem=str(err)
            row['status']='unresolved' if frozen else 'missing'
            break
    assert pending is None
    states=Counter(r['status'] for r in reviews)
    by_coin=Counter()
    for x in sold:
        by_coin[x['symbol']]+=x['net']
    net=sum(by_coin.values(),ZERO)
    gross=sum((s['gross'] for s in sold),ZERO)
    best=max([ZERO]+[s['net'] for s in sold])
    largest=max([ZERO]+list(by_coin.values()))
    top=min((coin for coin,gain in by_coin.items() if gain==largest and gain>0),default='')
    assert cash==8+net-frozen and len(sold)==states['bought']
    assert problem or len(reviews)==len(range(start,end,6))
    result=dict(reviews=len(reviews),sales=len(sold),gross=gross,cost=gross-net,net=net,
                stops=sum(x['reason']=='stop' for x in sold),best=best,top=top,
                missing=int(bool(problem)),unresolved=int(frozen>0),outstanding_debit=frozen,
                remaining_cash=cash,cash=None if problem else cash,problem=problem,
                no_best=None if problem else cash-best,no_asset=None if problem else cash-largest,
                h24=sum(x['hours']==24 for x in sold),h72=sum(x['hours']==72 for x in sold))
    result.update({name:states[name] for name in ('blank','busy','late','close','open')})
    return result,reviews,sold
