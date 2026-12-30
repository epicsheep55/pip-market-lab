"""PIP-332. Offline consistency checks on synthetic, anonymous numerical receipts.

No provider parser, attestation service, trading admission, file ingestion or I/O.
Callers cannot turn a synthetic match into observation or milestone credit.
"""
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
import json
import re


A = 500_000
M = 1_000_000
ORDER = ("buy", "sale")
PROFILE = "synthetic-fixed-order-74-v3"


def ceiling(x):
    return -(-x.numerator // x.denominator)


def highest(n):
    """Use only when constructing hypothetical vectors. Never alter a supplied minimum."""
    return n - (n * 74 // 10_000)


def interval(Q, q, U, V):
    """Feasible micro-USDC per raw token with exact reverse input q and one common mark."""
    return (max(F(97*A, 100*q), F(100*U, 103*q)),
            min(F(103*A, 100*Q), F(100*V, 97*q)))


def grid(bounds, places=6, decimals=6, rate=F(1)):
    """Closed interval of positive integer token-price ticks. No inference of actual prices."""
    lo, hi = bounds
    factor = F(10**(places+decimals), M) * rate
    return max(1, ceiling(lo*factor)), (hi*factor).__floor__()


def display(bounds, tick, places=6, decimals=6, rate=F(1)):
    """Sensitivity only. Include both half-unit ties when true rounding convention is unknown."""
    unit = F(M, 10**(places+decimals)) / rate
    bottom, top = (tick-F(1, 2))*unit, (tick+F(1, 2))*unit
    lo, hi = bounds
    if lo > hi or top < lo or bottom > hi:
        return "outside"
    if lo <= bottom <= top <= hi:
        return "inside"
    return "ambiguous"


class Hold(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise Hold(reason)


def positive(x):
    return type(x) is int and 0 < x < 2**64


def amount(s):
    need(type(s) is str and re.fullmatch(r"[1-9][0-9]{0,19}", s) and positive(int(s)),
         "raw_quantity")
    return int(s)


def decimal(s, reason, source=False):
    # Signed fixed-point decimal representation, no floating-point price comparison.
    need(type(s) is str and len(s) <= 40 and
         re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:[.][0-9]+)?", s), reason)
    n = Decimal(s)
    if source:
        # The archived guard uses Decimal(str(input)). Do not admit hidden precision.
        need(Decimal(str(float(n))) == n, reason)
    return F(n)


def fingerprint(packet):
    """Comparison only. A matching fingerprint cannot establish independent custody."""
    b = json.dumps(packet, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(b).hexdigest()


def shape(row, keys, reason):
    need(type(row) is dict and row.keys() == set(keys.split()), reason)


def example(Q=1_000_000, U=490_000, spot="0.5", rate="1", step=1):
    """Positive arithmetic controls only. None of these values are observations."""
    q, V = highest(Q), highest(U)
    def leg(side, t, outbound, nominal, minimum):
        return dict(side=side, key=step, asset=31, pool=42, request=side+"-1", after=None if side=="buy" else "buy-1",
                    amount=str(outbound), echo=str(outbound), nominal=str(nominal), minimum=str(minimum),
                    asked=74, reported=74, method="order", mode="ExactIn",
                    status="ok", route="route_passed", impact_pp="-0.25", impact_ratio="-0.0025",
                    spot=spot, rate=rate, decimals=6, expires_us=t+15*M,
                    events=[[stage,t+i*10_000] for i,stage in enumerate(
                        ("sent","received","route_checked","impact_checked","price_checked"))])
    p=dict(profile=PROFILE,key=step,asset=31,pool=42,venue="PumpSwap",plan=A,spot=spot,rate=rate,decimals=6,
           scan_us=7*M,phase_us=7_500_000,market_us=5*M,migration_us=6*M,review_us=14*M,publish_us=14_300_000,
           legs=[leg("buy",8*M,A,Q,q), leg("sale",11*M,q,U,V)], finish_us=12*M)
    mirror_for_test(p)
    return p


def wall(p):
    events=[(z,p[z+"_us"]) for z in ("market","migration","scan","phase")]
    events.extend((leg["side"]+"."+name,t) for leg in p["legs"] for name,t in leg["events"])
    events.extend((z,p[z+"_us"]) for z in ("finish","review","publish"))
    return events


def mirror_for_test(p):
    """Create synthetic clock controls only. A projected copy is never independent evidence."""
    p["monotonic_us"]=[[name,t+3*M] for name,t in wall(p)]


def timing(p):
    timeline=wall(p)
    ticks=p["monotonic_us"]
    need(type(ticks) is list and len(ticks)==len(timeline),"clock_count")
    for (name,t),tick in zip(timeline,ticks,strict=True):
        need(type(tick) is list and len(tick)==2 and tick[0]==name and positive(tick[1]) and positive(t),
             "clock_marker")
    a,b=dict(timeline),dict(ticks)
    # Accept either order for the two source clocks. The other clock must agree.
    order=sorted(("market","migration"),key=lambda k:(a[k],b[k])) + list(a)[2:]
    elapsed={order[0]:0}
    for u,v in zip(order,order[1:]):
        left,right=a[v]-a[u],b[v]-b[u]
        need(min(left,right)>=0,"clock_order")
        elapsed[v]=elapsed[u]+max(left,right)
    def apart(u,v):
        return min(a[v]-a[u],b[v]-b[u])
    def used(u,v):
        return elapsed[v]-elapsed[u]
    need(apart("buy.sent","sale.sent")>=2_125_000,"fixed_pacing")
    need(used("buy.sent","sale.sent")<=12*M and used("buy.sent","publish")<=60*M,"pair_time")
    need(used("buy.sent","finish")<=12*M,"fixed_finish")
    need(used("phase","finish")<20*M,"fixed_batch")
    need(apart("finish","review")>=35_000,"review_delay")
    need(used("scan","publish")<30*M,"fixed_cycle")
    for source in ("market","migration"):
        need(used(source,"publish")<=90*M,"source_age")
    for leg in p["legs"]:
        event=leg["side"]+".sent"
        need(a[event]+used(event,"publish")<leg["expires_us"],"expiry_unverified")


def _check(p, frozen):
    shape(p, "profile key asset pool venue plan spot rate decimals scan_us phase_us market_us migration_us "
          "review_us publish_us legs finish_us monotonic_us",
          "packet_shape")
    need(p["profile"] == PROFILE and p["venue"] == "PumpSwap" and positive(p["key"])
         and positive(p["asset"]) and positive(p["pool"]) and p["asset"]!=p["pool"]
         and positive(p["plan"]) and p["plan"] == A, "scope")
    need(type(p["legs"]) is list and len(p["legs"]) == 2, "leg_count")
    review = p["review_us"]
    scan = p["scan_us"]
    finish = p["finish_us"]
    need(all(positive(p[k]) for k in ("scan_us","market_us","migration_us","review_us","finish_us"))
         and all(p[k] <= scan <= finish <= review <= p[k]+90*M for k in ("market_us","migration_us")),
         "source_time")
    last = scan
    inputs = [A]
    outputs = []
    for side, leg in zip(ORDER, p["legs"], strict=True):
        shape(leg, "side key asset pool request after amount echo nominal minimum asked reported method mode "
              "status route impact_pp impact_ratio spot rate decimals expires_us events", "leg_shape")
        need(leg["side"] == side and all(positive(leg[k]) and leg[k]==p[k] for k in ("key","asset","pool"))
             and leg["request"] == side+"-1"
             and leg["after"] == (None if side=="buy" else "buy-1"), "binding")
        need(leg["method"] == "order" and leg["mode"] == "ExactIn"
             and all(type(leg[k]) is int and leg[k]==74 for k in ("asked","reported")), "order_terms")
        need(leg["status"] == "ok", side+"_status")
        need(amount(leg["amount"]) == amount(leg["echo"]) == inputs[-1], side+"_input")
        nominal, minimum = amount(leg["nominal"]), amount(leg["minimum"])
        need(minimum <= nominal and 0 <= minimum*10_000-nominal*9926 < 10_000, side+"_minimum")
        inputs.append(minimum)
        outputs.extend((nominal, minimum))
        need(leg["route"] == "route_passed", side+"_route")
        primary = abs(decimal(leg["impact_pp"], "impact_missing"))
        if leg["impact_ratio"] is not None:
            need(primary == abs(decimal(leg["impact_ratio"], "impact_missing"))*100, "impact_conflict")
        need(primary <= 1, side+"_impact")
        need(all(type(leg[k]) is type(p[k]) and leg[k]==p[k] for k in ("rate","spot","decimals")),
             "changed_reference")
        events=leg["events"]
        need(type(events) is list and len(events)==5, "event_count")
        for tag, event in zip(("sent","received","route_checked","impact_checked","price_checked"),
                              events,strict=True):
            need(type(event) is list and len(event)==2 and event[0]==tag, "event_sequence")
            now=event[1]
            need(positive(now) and last <= now <= finish, "event_time")
            last=now
        need(positive(leg["expires_us"]) and review < leg["expires_us"], "expiry_unverified")
    timing(p)
    lo, hi = interval(*outputs)
    need(lo <= hi, "no_common_reference")
    need(type(p["decimals"]) is int and 0 <= p["decimals"] <= 18, "token_precision")
    spot = decimal(p["spot"], "token_reference", source=True)
    rate = decimal(p["rate"], "usdc_reference", source=True)
    need(F(1,10**20) <= spot <= 10**20, "token_reference")
    need(F(995,1000) <= rate <= F(1005,1000), "usdc_reference")
    actual = spot*M / (10**p["decimals"] * rate)
    need(lo <= actual <= hi, "reference_outside")
    need(type(frozen) is str and fingerprint(p)==frozen, "unbound_review")
    return "synthetic_match"


def review(packet, frozen=None):
    """In-memory diagnostics. Every negative branch withholds prices and every branch holds credit."""
    try:
        why = _check(packet, frozen)
    except Hold as exc:
        why = str(exc)
    except (ValueError, TypeError, KeyError, RecursionError, IndexError, ArithmeticError):
        why = "invalid_packet"
    return dict(result=why, trusted=False, official_credit=0, trades=0, live_authority=False)
