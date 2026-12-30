"""Reconcile only retained, anonymous proof fields for a proposed positive."""
from decimal import Decimal
from fractions import Fraction as F


def decimal_text(value):
    if type(value) is not str or not 0<len(value)<=40:
        raise ValueError("decimal text")
    x=Decimal(value)
    if not x.is_finite() or abs(x.adjusted())>100:
        raise ValueError("range")
    return F(x)


def band(log):
    price=decimal_text(log["price"])
    rate=decimal_text(log["usdc_usd"])
    decimals=log["decimals"]
    if (not F(995,1000)<=rate<=F(1005,1000) or not F(1,10**20)<=price<=10**20
            or type(decimals) is not int or not 0<=decimals<=18):
        return False
    factor=rate*10**decimals/(1_000_000*price)
    for leg in ("entry","sale"):
        row=log["measures"][leg]
        receipt=log["amounts"][leg]
        if (not all(type(v) is int for v in receipt)
                or receipt!=[row["amount"],row["nominal"],row["minimum"]]):
            return False
        if not 0<=decimal_text(log["impact"][leg])<=1:
            return False
        midpoint=row["amount"]*(factor if leg=="entry" else 1/factor)
        if not 97*midpoint<=100*row["minimum"]<=100*row["nominal"]<=103*midpoint:
            return False
    return True


def stamp(values):
    if len(values)!=2 or any(type(v) is not int or not 0<=v<2**64 for v in values):
        raise ValueError("invalid dual clock")
    return tuple(values)


def at(data,key):
    return stamp((data[key+"_us"],data[key+"_ns"]))


def floor(t):
    return t[0]//1000,t[1]


def ns(t):
    return t[0]*1000,t[1]


def span(a,b):
    diff=(b[0]-a[0],b[1]-a[1])
    if min(diff)<0:
        raise ValueError("backwards")
    return max(diff)


def dispatch_ok(req):
    start=stamp((req["us"],req["ns"]))
    sent=at(req,"send")
    return span(ns(start),ns(sent))<20_000_000


def clock_chain(c,log,legs):
    seen=log["handshakes"]
    events=["entry","entry_done","sale","sale_done","finish","review","publish"]
    if set(seen)!=set(events):
        return False
    t=[stamp(seen[k]) for k in events]
    t.insert(6,stamp(c["batch_review"]))
    t.append(stamp(c["batch_publish"]))
    if not (floor(t[4])==at(log,"finish") and log["entry_minimum"]==log["measures"]["entry"]["minimum"]):
        return False
    start=ns(at(c,"screen"))
    stage=ns(at(log,"begin"))
    span(start,stage)
    span(stage,ns(at(c,"enrolled")))
    span(at(c,"enrolled"),floor(t[0]))
    span(floor(t[4]),at(c,"review"))
    span(at(c,"review"),floor(t[5]))
    accepted=at(log,"entry_ok")
    span(floor(t[1]),accepted)
    span(accepted,floor(t[2]))
    for i,side in enumerate(("entry","sale")):
        a,b=floor(t[2*i]),floor(t[2*i+1])
        mark=log["measures"][side]
        if a!=at(mark,"dispatch") or b!=at(mark,"receipt"):
            return False
        sent=at(legs[i],"send")
        span(a,sent)
        span(sent,b)
        exact=stamp((legs[i]["send_wall_ns"],legs[i]["send_ns"]))
        span(t[2*i],exact)
        span(exact,t[2*i+1])
    elapsed=[span(a,b) for a,b in zip(t,t[1:])]
    return (span(start,t[-1])<30_000_000_000 and span(stage,t[0])+sum(elapsed[:4])<20_000_000_000
            and sum(elapsed[:4])<=12_000_000_000
            and min(t[2][i]-t[0][i] for i in (0,1))>=2_125_000_000)


def verify(c,row,info,log,requests):
    """Extra requirements. Earlier stages already confirmed enrollment, rates and clocks."""
    slot=row["slot"]
    same=[r for r in requests if r["position"]==c["position"]]
    legs=[r for r in same if r["slot"]==slot]
    mark=[r for r in same if r["kind"]=="price" and slot in r.get("recipient_slots",[])]
    try:
        if (slot not in c["assigned_slots"] or info["method"]!="order" or type(info["bps"]) is not int
                or info["bps"]!=74 or type(info["gas_micro"]) is not int or
                info["gas_micro"]!=20000 or info["features"]["whale_wallets"] is not None):
            return "unverified","original_scope"
        if (len(mark)!=1 or len(legs)!=2 or [r["kind"] for r in legs]!=["entry","sale"]
            or log.get("prepared_starts")!=2 or type(log["prepared_starts"]) is not int
            or slot not in mark[0]["slots"] or any(type(r["status"]) is not int or r["status"]!=200
                or not dispatch_ok(r) for r in mark+legs)):
            return "unverified","source_or_send"
        span(at(mark[0],"send"),at(log,"begin"))
        for r,name in zip(legs,("entry","sale")):
            if (r["method"]!="order" or type(r["bps"]) is not int or r["bps"]!=74
                    or type(r["amount"]) is not int or r["amount"]!=log["measures"][name]["amount"]):
                return "failure","requested_leg"
        if not band(log):
            return "failure","price_or_impact"
        if not clock_chain(c,log,legs):
            return "late","shared_or_leg_clock"
    except (KeyError,IndexError,TypeError,ArithmeticError,ValueError):
        return "unverified","insufficient_receipt"
    return "success","verified_summary"
