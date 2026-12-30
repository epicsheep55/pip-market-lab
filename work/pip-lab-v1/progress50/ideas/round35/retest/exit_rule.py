"""One decision on D+6 close. Reuse the released daily sale if the exit is unchanged."""
from datetime import UTC, datetime
from decimal import Decimal as D, ROUND_FLOOR, localcontext

H = 3600
DOWN = D(".999")
NUMERIC = "units buy sell debit credit net gross".split()


class Unpriced(ValueError):
    pass


def stamp(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m-%dT%H:%MZ")


def term(mapping, name):
    try:
        value = D(mapping[name])
    except (ArithmeticError, KeyError, TypeError, ValueError) as error:
        raise Unpriced("invalid " + name) from error
    if not value.is_finite():
        raise Unpriced("nonfinite " + name)
    return value


def price(hours, t, field):
    try:
        value = term(hours[t], field)
    except (KeyError, Unpriced) as error:
        raise Unpriced(stamp(t)+" absent "+field) from error
    if value <= 0:
        raise Unpriced(stamp(t)+" nonpositive "+field)
    return value


def proceeds(raw, q, terms, fixed):
    tick = terms["tick"]
    sell = (raw*DOWN/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
    gross = sell*q
    if (sell <= 0 or q < terms["minimum"] or q > terms["maximum"] or q % terms["step"]
            or gross < max(terms["quote_min"], terms["min_funds"]) or gross > terms["quote_max"]):
        raise Unpriced("ineligible sale or interim mark")
    return sell, gross*DOWN-fixed


def reuse(daily, d, required_stop=None):
    sale = {k:daily[k] for k in ("entry","exit","reason")}
    sale.update({k:term(daily,k) for k in NUMERIC})
    if required_stop is not None:
        if sale["reason"] != "stop" or sale["exit"] != stamp(required_stop):
            raise Unpriced("archived stop disagrees with held lows")
    elif not ((sale["reason"]=="time" and sale["exit"]==stamp(d+25*H)) or
              (sale["reason"]=="stop" and stamp(d+7*H) < sale["exit"] < stamp(d+25*H))):
        raise Unpriced("inconsistent daily exit")
    return sale


def checked_stop(daily, d, t, hours, terms, fixed):
    sale = reuse(daily, d, t)
    raw = min(price(hours,t,"open"),sale["buy"]*D(".85"))
    sell, credit = proceeds(raw,sale["units"],terms,fixed)
    gross = sale["units"]*(raw-price(hours,d+H,"open"))
    if (sell,credit,credit-sale["debit"],gross) != tuple(sale[k] for k in ("sell","credit","net","gross")):
        raise Unpriced("inconsistent archived stop price or amount")
    return sale


def evaluate(d, daily, rule, hours, micro):
    """Process only a purportedly valid funded lot. All times are hourly UTC epoch seconds."""
    with localcontext() as ctx:
        ctx.prec = 50
        terms = {k:term(rule,k) for k in ("minimum","maximum","step","tick","quote_min","quote_max","min_funds")}
        q, buy, debit = (term(daily,k) for k in ("units","buy","debit"))
        fixed = D(micro)/1_000_000
        if daily["entry"] != stamp(d+H) or debit != q*buy*D("1.001")+fixed:
            raise Unpriced("invalid original purchase")
        stop = buy*D(".85")
        for h in range(1,7):
            t = d+h*H
            if price(hours,t,"low") <= stop:
                return checked_stop(daily,d,t,hours,terms,fixed), dict(status="stopped", close="", estimate="")
            close = price(hours,t,"close")
            _, estimate = proceeds(close,q,terms,fixed)
        request = estimate < debit
        assessment = dict(status="request" if request else "keep", close=close, estimate=estimate)
        intervening = d+7*H
        if price(hours,intervening,"low") <= stop:
            return checked_stop(daily,d,intervening,hours,terms,fixed), assessment
        proceeds(price(hours,intervening,"close"),q,terms,fixed)
        if not request:
            return reuse(daily,d), assessment
        original_open = price(hours,d+H,"open")
        raw = price(hours,d+8*H,"open")
        sell, credit = proceeds(raw,q,terms,fixed)
        sale = dict(entry=daily["entry"], exit=stamp(d+8*H), reason="early", units=q,
                    buy=buy, sell=sell, debit=debit, credit=credit, net=credit-debit,
                    gross=q*(raw-original_open))
        return sale, assessment
