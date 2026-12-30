"""Independent 30 Dec 2026 paper quote audit. No client, external data or news."""
from datetime import date
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re

CORE=tuple("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
REFERENCES={"SPY":("ARCX","B"),"VNQ":("ARCX","B"),"TEVA":("XNYS","A")}
SYMBOLS=tuple(sorted(CORE+tuple(REFERENCES)))
SECOND=10**9
PATTERN=re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])(?:\.([0-9]{1,9}))?(Z|[+-][0-9]{2}:[0-9]{2})")
DAY=date(2026,12,30).toordinal()*86400*SECOND
GATES={phase:DAY+60*(17*60+minute)*SECOND for phase,minute in (("entry",38),("exit",53))}


def require(ok,message):
    if not ok:
        raise ValueError(message)


def ns(value, *, market_clock=False):
    m=PATTERN.fullmatch(value) if type(value) is str and len(value)<=35 else None
    require(m is not None,"time")
    day,hour,minute,second,fraction,zone=m.groups()
    require(zone in ("Z","+00:00") or market_clock and zone=="-05:00","time zone")
    d=date.fromisoformat(day)
    elapsed=(int(hour)+(5 if zone=="-05:00" else 0))*3600+int(minute)*60+int(second)
    return (d.toordinal()*86400+elapsed)*SECOND+int((fraction or "").ljust(9,"0"))


def _price(value):
    require(type(value) in (int,float,Decimal),"price")
    p=Decimal(str(value))
    require(p.is_finite() and Decimal("0.000001")<=p<=Decimal(10_000_000)
            and p.as_tuple().exponent>=-10,"price")
    return Fraction(p)


def _regular(stamp):
    # Both frozen windows occur during US Eastern standard time. Preserve
    # upstream weekday behavior before the narrower dated window check.
    days,seconds=divmod(stamp,86400*SECOND)
    local=date.fromordinal(days)
    return (local.year>=2007 and local.weekday()<5
            and (14*3600+30*60)*SECOND<=seconds<21*3600*SECOND)


def assess(symbol, raw_quote, received_utc):
    require(type(symbol) is str and symbol in SYMBOLS,"symbol outside roster")
    seen=ns(received_utc)
    require(date(2000,1,1).toordinal()*86400*SECOND<=seen<date(2100,1,1).toordinal()*86400*SECOND,
            "receipt out of scope")
    row=raw_quote
    result={"symbol":symbol,"status":"identity"}
    if type(row) is not dict:
        return result
    expected={"S":symbol,"symbol":symbol,"currency":"USD","country":"US","feed":"iex"}
    if any(row.get(k,v)!=v for k,v in expected.items()):
        return result
    primary,tape=REFERENCES.get(symbol,("XNAS","C"))
    if row.get("venue","IEX")!="IEX" or row.get("primary",primary)!=primary or row.get("z")!=tape:
        return dict(result,status="listing or tape")
    if row.get("ax")!="V" or row.get("bx")!="V":
        return dict(result,status="venue")
    try:
        source=ns(row.get("t"))
    except ValueError:
        return dict(result,status="time")
    lag=seen-source
    result.update(age_ns=lag,source_utc=row["t"])
    if lag<0:
        return dict(result,status="future")
    if lag>90*SECOND:
        return dict(result,status="old")
    if symbol in REFERENCES:
        return dict(result,status="instrument under review")
    if not _regular(source) or not _regular(seen):
        return dict(result,status="outside regular clock")
    try:
        bid,ask=_price(row.get("bp")),_price(row.get("ap"))
        require(ask>bid,"locked or crossed")
        require(all(type(row.get(k)) is int and 0<row[k]<=10**9 for k in ("as","bs")),"size")
    except (ValueError,InvalidOperation,OverflowError):
        return dict(result,status="price or depth")
    if type(row.get("c")) is not list or row.get("c")!=["R"]:
        return dict(result,status="condition unverified")
    spread=20000*(ask-bid)/(ask+bid)
    result.update(spread_bps_exact=str(spread),bid_units=row["bs"],ask_units=row["as"])
    if lag>5*SECOND:
        return dict(result,status="too old for paper")
    if spread>25:
        return dict(result,status="spread over 25 bps")
    return dict(result,status="pass")


def frame(phase, *, start_utc,clock_utc,is_open,received_utc):
    """Enforce the independent observation window before any use of a quote."""
    require(type(phase) is str and phase in GATES,"phase")
    start=ns(start_utc)
    receipt=ns(received_utc)
    provider=ns(clock_utc,market_clock=True)
    lower=GATES[phase]
    require(lower<=start<=receipt<lower+120*SECOND,"observation window")
    require(is_open is True,"market not confirmed open")
    require(0<=receipt-provider<=30*SECOND,"market clock age")
    return receipt


def screen(payload, *, phase, start_utc,clock_utc,is_open,received_utc):
    frame(phase,start_utc=start_utc,clock_utc=clock_utc,is_open=is_open,received_utc=received_utc)
    require(type(payload) is dict and payload.get("feed","iex")=="iex" and
            not set(payload).intersection(("error","message","code")),"envelope")
    quotes=payload.get("quotes")
    require(type(quotes) is dict and set(quotes)<=set(SYMBOLS),"roster")
    rows={s:(assess(s,quotes[s],received_utc) if s in quotes else {"symbol":s,"status":"missing"})
          for s in SYMBOLS}
    ranks=sorted((Fraction(r["spread_bps_exact"]),s)
                 for s,r in rows.items() if r["status"]=="pass")
    return dict(phase=phase,receipt_utc=received_utc,rows=rows,
                spread_order=[s for spread,s in ranks],orders=0,research_only=True)


def pair(entry,exit,symbol,quantity):
    """Separate quote and receipt gates. No substitution or monetary accounting."""
    require(type(quantity) in (int,Decimal,Fraction) and
            (type(quantity) is not Decimal or quantity.is_finite()) and quantity>0,"quantity")
    require(type(symbol) is str and symbol in CORE,"non-core")
    require(entry["phase"]=="entry" and exit["phase"]=="exit","phase order")
    delta=ns(exit["receipt_utc"])-ns(entry["receipt_utc"])
    require(780*SECOND<=delta<=1020*SECOND,"receipt separation")
    first,last=entry["rows"][symbol],exit["rows"][symbol]
    require(first["symbol"]==last["symbol"]==symbol,"identity mismatch")
    require(first["status"]=="pass" and quantity<=first["ask_units"],"bad entry")
    if last["status"]!="pass":
        return "open_exit_withheld"
    if ns(last["source_utc"])<=ns(first["source_utc"]):
        return "open_source_not_newer"
    if quantity>last["bid_units"]:
        return "open_insufficient_bid"
    return "both_quote_checks_pass"
