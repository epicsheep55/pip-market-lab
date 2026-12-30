"""A single D+24 extension test. All hour labels are integer UTC epoch seconds."""
from datetime import UTC, datetime
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext

H = 3600
CAP, FLOOR = D(".62"), D(".42")
UP, DOWN, STOP = D("1.001"), D(".999"), D(".85")
MONEY = "units buy sell debit credit net gross".split()


class Unpriced(ValueError):
    pass


def stamp(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m-%dT%H:%MZ")


def number(data, name):
    try:
        x=D(data[name])
    except (ArithmeticError, KeyError, ValueError, TypeError) as e:
        raise Unpriced("absent "+name) from e
    if not x.is_finite():
        raise Unpriced("nonfinite "+name)
    return x


def price(hours,t,field):
    try:
        x=number(hours[t],field)
    except (KeyError,Unpriced) as e:
        raise Unpriced(stamp(t)+" missing "+field) from e
    if x<=0:
        raise Unpriced(stamp(t)+" invalid "+field)
    return x


def rules(rule):
    return {k:number(rule,k) for k in ("minimum","maximum","step","tick","quote_min","quote_max","min_funds")}


def ticked(raw,r,buy=False):
    t=r["tick"]
    rounding=ROUND_CEILING if buy else ROUND_FLOOR
    return (raw*(UP if buy else DOWN)/t).to_integral_value(rounding=rounding)*t


def valid(q,px,r):
    return (px>0 and r["minimum"]<=q<=r["maximum"] and q%r["step"]==0 and
            max(r["quote_min"],r["min_funds"])<=q*px<=r["quote_max"])


def fit(cap,ref,rule,micro):
    with localcontext() as ctx:
        ctx.prec=50
        cap,ref,r,x=D(cap),D(ref),rules(rule),D(micro)/1000000
        if not ref.is_finite() or ref<=0:
            raise Unpriced("invalid order reference")
        if cap<FLOOR*UP+x:
            return None
        buy=ticked(ref,r,True)
        step=r["step"]
        q=((cap-x)//(buy*step*UP))*step
        cost=q*buy*UP+x
        assert cost<=cap<cost+step*buy*UP
        if q*buy<FLOOR or not valid(q,buy,r) or not valid(q,ticked(buy*STOP,r),r):
            return None
        return dict(units=q,buy=buy,debit=cost)


def proceeds(q,raw,r,micro):
    sell=ticked(raw,r)
    if not valid(q,sell,r):
        raise Unpriced("invalid sale or interim mark")
    return sell,q*sell*DOWN-D(micro)/1000000


def liquidate(order,d,at,reason,raw,rule,hours,micro):
    q,buy,debit=(number(order,k) for k in ("units","buy","debit"))
    sell,credit=proceeds(q,raw,rule,micro)
    return dict(entry=stamp(d+H),exit=stamp(at),reason=reason,units=q,buy=buy,sell=sell,
                debit=debit,credit=credit,net=credit-debit,gross=q*(raw-price(hours,d+H,"open")))


def held(order,d,first,expiry,rule,hours,micro):
    q,buy=number(order,"units"),number(order,"buy")
    for h in range(first,expiry):
        at=d+h*H
        if price(hours,at,"low")<=buy*STOP:
            return liquidate(order,d,at,"stop",min(buy*STOP,price(hours,at,"open")),rule,hours,micro)
        proceeds(q,price(hours,at,"close"),rule,micro)
    return None


def scheduled(order,d,expiry,rule,hours,micro):
    at=d+expiry*H
    return liquidate(order,d,at,"time",price(hours,at,"open"),rule,hours,micro)


def original(d,symbol,cap,rule,hours,micro):
    """Only called for a genuinely unmatched purchase cap."""
    r=rules(rule)
    if fit(cap,price(hours,d-H,"close"),r,micro) is None:
        return "close",None
    order=fit(cap,price(hours,d+H,"open"),r,micro)
    if order is None:
        return "open",None
    try:
        sale=held(order,d,1,25,r,hours,micro) or scheduled(order,d,25,r,hours,micro)
    except Unpriced as problem:
        problem.debit=order["debit"]
        raise
    return "ok",dict(symbol=symbol,**sale)


def same(saved,actual):
    if any(saved.get(k)!=actual[k] for k in ("entry","exit","reason")):
        raise Unpriced("archived sale time or reason disagrees")
    if any(number(saved,k)!=actual[k] for k in MONEY):
        raise Unpriced("archived sale amounts disagree")
    return actual


def evaluate(d,daily,rule,hours,micro,fresh,free,end,shadow=None):
    """Free cash is measured after the original purchase. Shadow is an optional verified gate."""
    with localcontext() as ctx:
        ctx.prec=50
        r=rules(rule)
        q,buy,debit=(number(daily,k) for k in ("units","buy","debit"))
        if (daily.get("entry")!=stamp(d+H) or d+25*H>=end or not valid(q,buy,r)
                or buy!=ticked(price(hours,d+H,"open"),r,True) or q*buy<FLOOR
                or debit!=q*buy*UP+D(micro)/1000000 or debit>CAP or D(free)<0):
            raise Unpriced("invalid purchase")
        cap=min(CAP,D(free)/10)
        metadata=dict(review=stamp(d+24*H),fresh=fresh,cap=cap)
        prior=held(daily,d,1,24,r,hours,micro)
        if prior:
            return same(daily,prior),dict(**metadata,status="stopped")
        if d+49*H>=end:
            status="late"
        elif fresh!=daily["symbol"]:
            status="different"
        elif shadow is not None:
            assert cap==CAP and shadow in ("ok","close","open")
            status="extended" if shadow=="ok" else shadow
        elif fit(cap,price(hours,d+17*H,"close"),r,micro) is None:
            status="close"
        elif fit(cap,price(hours,d+19*H,"open"),r,micro) is None:
            status="open"
        else:
            status="extended"
        renewal=dict(**metadata,status=status)
        stop=held(daily,d,24,25,r,hours,micro)
        if stop:
            return same(daily,stop),renewal
        if daily.get("reason")!="time" or daily.get("exit")!=stamp(d+25*H):
            raise Unpriced("inconsistent first-day expiry")
        if status!="extended":
            return same(daily,scheduled(daily,d,25,r,hours,micro)),renewal
        sale=held(daily,d,25,49,r,hours,micro) or scheduled(daily,d,49,r,hours,micro)
        return sale,renewal
