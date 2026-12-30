"""Pure comparison of filtered, indicative receipts. No I/O, broker, news or account APIs."""
from collections import Counter
from datetime import date
from decimal import Context, Decimal as D, localcontext, ROUND_HALF_EVEN
import re

SECOND=10**9
GAP=900*SECOND
RULE_UTC="2026-12-30T17:14:00Z"
DATES=("2026-12-30","2026-12-31")
SYMBOLS=tuple("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
ROSTER=set(SYMBOLS)|{"TEVA","SPY","VNQ"}
LIMITS=("8","40000")
HEAD={"research_only","orders","source","observed_utc","requested","received","recent","rows"}
EXTRA={"monotonic_ns","feed"}
ROW={"symbol","country","primary","currency","venue","status","eligible","source_utc",
     "age_ms","bid","ask","spread_bps","bid_round_lots","ask_round_lots"}
PROOF={"z":"C","ax":"V","bx":"V","c":["R"],"feed":"iex"}
STAMP=re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([01]\d|2[0-3]):([0-5]\d):([0-5]\d)\.([0-9]{9})Z",re.ASCII)
PRICE=re.compile(r"(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,10})?")
MONEY=("price_change","midpoint_change","half_spreads","fees","entry_cost","proceeds","net",
       "stress_entry_cost","stress_proceeds","stress_net")


def point(x):
    m=STAMP.fullmatch(x) if type(x) is str and len(x)==30 else None
    if not m:
        return None
    day,h,minute,s,ns=m.groups()
    try:
        seconds=(date.fromisoformat(day)-date(1970,1,1)).days*86400
    except ValueError:
        return None
    return (seconds+int(h)*3600+int(minute)*60+int(s))*SECOND+int(ns)


def rule_floor():
    return point(RULE_UTC[:-1]+".000000000Z")


def in_scope(t):
    if t is None:
        return False
    return any(point(day+"T14:30:00.000000000Z")<=t<point(day+"T21:00:00.000000000Z")
               for day in DATES)


def diff(a,b):
    return b-a if a is not None and b is not None else None


def term(x):
    return type(x) is int and 0<x<=1_000_000_000


def decimal(x):
    if type(x) is str and len(x)<=19 and PRICE.fullmatch(x):
        v=D(x)
        if D("0.000001")<=v<=D("10000000"):
            return v
    return None


def show(v):
    s=format(v,"f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def receipt(doc):
    # No opaque keys or unfiltered payloads are propagated to the caller.
    if type(doc) is not dict or not HEAD<=doc.keys()<=HEAD|EXTRA:
        return None,None,None,{},"receipt_unavailable"
    t=point(doc["observed_utc"])
    mark=doc.get("monotonic_ns")
    mono=mark if type(mark) is int and 0<=mark<2**63 else None
    public=doc["observed_utc"] if t is not None else None
    def fail(reason):
        return public,t,mono,{},reason
    if (doc["research_only"] is not True or type(doc["orders"]) is not int or doc["orders"]!=0
        or doc["source"]!="Alpaca IEX only" or doc.get("feed","iex")!="iex"):
        return fail("source_invalid")
    if t is None:
        return fail("receipt_time_invalid")
    rows=doc["rows"]
    if type(rows) is not list or len(rows)!=len(ROSTER) or not all(
            type(r) is dict and type(r.get("symbol")) is str and r["symbol"] in ROSTER for r in rows):
        return fail("roster_invalid")
    table={r["symbol"]:r for r in rows}
    if set(table)!=ROSTER:
        return fail("roster_duplicate_or_missing")
    expected={"requested":len(ROSTER),"received":sum(r.get("status")!="missing" for r in rows),
              "recent":sum(r.get("status")=="recent IEX" for r in rows)}
    if any(type(doc[k]) is not int or doc[k]!=v for k,v in expected.items()):
        return fail("counts_invalid")
    if any(table[s].get("status")=="recent IEX" for s in ROSTER-set(SYMBOLS)):
        return fail("review_only_instrument")
    return public,t,mono,table,None


def inspect(receipt,symbol):
    _,seen,_,rows,err=receipt
    if err:
        return None,None,None,err
    r=rows[symbol]
    quoted=point(r.get("source_utc"))
    age=diff(quoted,seen)
    def fail(reason):
        return quoted,age,None,reason
    if (set(r)-(ROW|PROOF.keys()) or r.get("eligible") is not False
        or r.get("primary")!="XNAS" or r.get("country")!="US" or r.get("currency")!="USD"
        or r.get("venue")!="IEX" or any(k in r and r[k]!=v for k,v in PROOF.items())):
        return fail("identity_or_proof")
    if r.get("status")!="recent IEX":
        codes={"missing":"missing","future":"future","old":"old","outside regular clock":"outside_session",
               "price or depth":"price_or_depth","condition unverified":"condition",
               "venue":"venue","listing or tape":"listing","identity":"identity","time":"time"}
        return fail(codes.get(r["status"],"unconfirmed") if type(r.get("status")) is str else "unconfirmed")
    if quoted is None or type(r.get("age_ms")) is not int or r["age_ms"]!=age//1_000_000:
        return fail("age_mismatch")
    if age<0 or age>90*SECOND:
        return fail("future" if age<0 else "old")
    bid,ask=decimal(r.get("bid")),decimal(r.get("ask"))
    if bid is None or ask is None or bid>=ask:
        return fail("price_invalid")
    if not (term(r.get("bid_round_lots")) and term(r.get("ask_round_lots"))):
        return fail("size_unverified")
    spread=D(20000)*(ask-bid)/(ask+bid)
    if r.get("spread_bps")!=format(spread.quantize(D(".01"),rounding=ROUND_HALF_EVEN),"f"):
        return fail("spread_mismatch")
    return quoted,age,(bid,ask),None


def money(row,early,late):
    b1,a1=early
    b2,a2=late
    left,right=(a1-b1)/2,(a2-b2)/2
    move=(a2+b2-a1-b1)/2
    gross=b2-a1
    if gross!=move-left-right:
        raise ArithmeticError("Spread mismatch")
    opened=a1*D("1.0005")+1
    recovered=b2*D("0.9995")-1
    entry=(a1+left)*D("1.002")+1
    exit_value=(b2-right)*D("0.998")-1 if b2>right else None
    net=recovered-opened
    row.update(price_change=show(gross),midpoint_change=show(move),half_spreads=show(left+right),
               fees=show(gross-net),entry_cost=show(opened),proceeds=show(recovered),net=show(net),
               stress_entry_cost=show(entry),stress_proceeds=show(exit_value) if exit_value is not None else None,
               stress_net=show(exit_value-entry) if exit_value is not None else None)
    for key in LIMITS:
        fit=opened<=D(key)
        stress_fit=entry<=D(key)
        backed=fit and recovered>=0 and row["supported"]
        robust=backed and row["tighter"] and stress_fit and net>0 and exit_value is not None and exit_value>entry
        row["budgets"][key]=dict(affordable=fit,stress_affordable=stress_fit,
                                  supported=backed,resilient=robust)


def compare(name,a,b,wall,mono):
    x,age1,first,left=inspect(a,name)
    y,age2,second,right=inspect(b,name)
    gap=diff(x,y)
    reasons=[]
    if left:
        reasons.append("first_"+left)
    if right:
        reasons.append("second_"+right)
    matched=not reasons
    if wall is not None and wall<GAP:
        reasons.append("receipt_gap_short")
    if gap is not None and gap<GAP:
        reasons.append("source_gap_short")
    if matched:
        clocks=(x,y,a[1],b[1])
        if min(clocks)<=rule_floor():
            reasons.append("before_or_at_rule")
        if not all(map(in_scope,clocks)) or len({t//(86400*SECOND) for t in clocks})!=1:
            reasons.append("outside_same_session")
        if max(age1,age2)>30*SECOND:
            reasons.append("older_than_30s")
    descriptive=not reasons
    if descriptive:
        if mono is None:
            reasons.append("monotonic_unavailable")
        elif mono<GAP:
            reasons.append("monotonic_gap_short")
        elif abs(mono-wall)>SECOND:
            reasons.append("elapsed_disagreement")
    supported=not reasons
    budgets={k:dict(affordable=None,stress_affordable=None,supported=False,resilient=False) for k in LIMITS}
    row=dict(symbol=name,eligible=False,matched=matched,descriptive=descriptive,supported=supported,
             tighter=supported and max(age1,age2)<=10*SECOND,age_ns=[age1,age2],
             source_gap_ns=gap,status="model_only" if supported else "descriptive" if descriptive else "held",
             reasons=reasons,budgets=budgets,**dict.fromkeys(MONEY))
    if descriptive:
        money(row,first,second)
    return row


def analyze(first_quotes:dict,second_quotes:dict):
    """Two already filtered, privately retained quote records. No real fill or eligibility."""
    with localcontext(Context(prec=80,rounding=ROUND_HALF_EVEN)):
        a,b=receipt(first_quotes),receipt(second_quotes)
        wall,mono=diff(a[1],b[1]),diff(a[2],b[2])
        rows=[compare(s,a,b,wall,mono) for s in SYMBOLS]
        summary={field:sum(r[field] for r in rows) for field in
                 ("matched","descriptive","supported","tighter")}
        summary["requested"]=len(SYMBOLS)
        summary["held"]=len(rows)-summary["descriptive"]
        summary["by_budget"]={}
        summary["reasons"]=dict(sorted(Counter(s for r in rows for s in r["reasons"]).items()))
        for limit in LIMITS:
            feasible=[r for r in rows if r["budgets"][limit]["supported"]]
            summary["by_budget"][limit]=dict(
                affordable=sum(r["budgets"][limit]["affordable"] is True for r in rows),
                supported=len(feasible),resilient=sum(r["budgets"][limit]["resilient"] for r in rows),
                positive=sum(D(r["net"])>0 for r in feasible),flat=sum(D(r["net"])==0 for r in feasible),
                negative=sum(D(r["net"])<0 for r in feasible),
                unknown_or_unsupported=len(rows)-len(feasible))
        return dict(research_only=True,orders=0,indicative_only=True,eligible=False,
                    verified_fills=0,rule_utc=RULE_UTC,observed_utc=[a[0],b[0]],
                    receipt_gap_ns=wall,monotonic_gap_ns=mono,summary=summary,rows=rows)
