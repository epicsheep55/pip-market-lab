"""Offline check using retained market fields only. No producer imports or calls."""
from datetime import datetime, date
from decimal import Decimal as D, ROUND_HALF_EVEN
from hashlib import sha256
import json
from pathlib import Path
import re

PAPER = Path(__file__).resolve().parents[3]/"operator/paper"
RAW = "4d72ccbb037f244e431b2eb25215912d02d0c325a2619b05e6c8e0024b87b865"
PLAN = "fcaacf3e055751c2ca488679c81712ff2efd3b5f918fe8ef55683346ddc89ebc"
PRIOR = "ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030"
NS = 10**9
REGULAR = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split()
OUT = {"TEVA","SPY","VNQ"}


def _ns(stamp):
    # Integer nanoseconds relative to this study date, preserving all nine digits.
    m = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.([0-9]{1,9}))?(?:Z|\+00:00)",stamp)
    if not m:
        raise ValueError("ambiguous time")
    t = datetime.fromisoformat(m[1])
    seconds = (t.date()-date(2026,12,30)).days*86400+t.hour*3600+t.minute*60+t.second
    return seconds*NS+int((m[2] or "").ljust(9,"0"))


OPEN, CLOSE = 52200*NS, 75600*NS
BEGIN, END = 63600*NS, 63900*NS


def _price(p):
    return (type(p) in (D,int) and D(p).is_finite() and D("0.000001")<=p<=10**7
            and D(p).as_tuple().exponent>=-10)


def _test(q,received,at=None,*,omit_age=False):
    if not q:
        return "missing"
    if q.get("ax")!="V" or q.get("bx")!="V" or q.get("z")!="C" or q.get("c")!=["R"]:
        return "market"
    b,a=q.get("bp"),q.get("ap")
    if not _price(a) or not _price(b) or b>=a:
        return "price"
    if any(type(q.get(k)) is not int or not 1<=q[k]<=10**9 for k in ("as","bs")):
        return "size"
    try:
        stamp = _ns(q.get("t")) if at is None else at
    except (TypeError,ValueError):
        return "time"
    if not (OPEN<=stamp<CLOSE and OPEN<=received<CLOSE):
        return "session"
    if stamp>received:
        return "future"
    if not omit_age and received-stamp>5*NS:
        return "stale"
    # 20,000(a-b) <= 25(a+b) is equivalent to 799a <= 801b.
    return "eligible" if 799*a<=801*b else "wide"


def _group(symbols,quotes,received):
    results={s:_test(quotes.get(s),received) for s in symbols}
    return dict(total=len(symbols), missing=sum(r=="missing" for r in results.values()),
                stale=sum(r=="stale" for r in results.values()),
                recent_wide=sorted(s for s,v in results.items() if v=="wide"),
                eligible=sorted(s for s,v in results.items() if v=="eligible"))


def _sensitivity(panel,quotes,requested,seen):
    """One-at-a-time counterfactual checks. Keep the official test intact."""
    age_relaxed, rounded, changed, future = [], [], [], []
    for s in sorted(panel):
        q=quotes.get(s)
        result=_test(q,seen)
        if result!=_test(q,requested):
            changed.append(s)
        if not q:
            continue
        if _ns(q["t"])>requested:
            future.append(s)
        if result!="eligible" and _test(q,seen,omit_age=True)=="eligible":
            age_relaxed.append(s)
        if result=="wide":
            a,b=D(q["ap"]),D(q["bp"])
            bp=20000*(a-b)/(a+b)
            if bp.quantize(D("1"),rounding=ROUND_HALF_EVEN)<=25:
                rounded.append(s)
    assert not age_relaxed and rounded==["MSFT"] and not changed and not future
    return dict(ignoring_age_adds=age_relaxed,integer_bps_adds=rounded,
                changed_at_receipt=changed,newer_than_request=future)


def _fixtures():
    q = dict(ax="V",bx="V",z="C",c=["R"],ap=801,bp=799,bs=1,t="2026-12-30T17:40:00Z")
    q["as"]=10**9
    cases = [
        (q, BEGIN+5*NS, BEGIN,"eligible"), (q,BEGIN+5*NS+1,BEGIN,"stale"),
        (q,BEGIN,BEGIN+1,"future"), (q,BEGIN,BEGIN,"eligible"),
        (q,OPEN,OPEN,"eligible"), (q,OPEN,OPEN-1,"session"),
        (q,CLOSE-1,CLOSE-1,"eligible"), (q,CLOSE,CLOSE,"session"),
        (q|{"ap":D("801.0000000001")},BEGIN,BEGIN,"wide"),
        (q|{"ap":799},BEGIN,BEGIN,"price"), (q|{"ap":798},BEGIN,BEGIN,"price"),
        (q|{"bp":D("798.99999999999")},BEGIN,BEGIN,"price"),
        (q|{"bs":True},BEGIN,BEGIN,"size"), (q|{"as":0},BEGIN,BEGIN,"size"),
        (q|{"bs":10**9+1},BEGIN,BEGIN,"size"), (q|{"z":"A"},BEGIN,BEGIN,"market"),
        (q|{"ax":"N"},BEGIN,BEGIN,"market"), (q|{"c":["R","R"]},BEGIN,BEGIN,"market"),
        (q|{"t":"2026-12-30T17:40:00"},BEGIN,None,"time"),
        (q|{"t":None},BEGIN,None,"time"), (None,BEGIN,None,"missing"),
    ]
    for quote,receipt,stamp,wanted in cases:
        assert _test(quote,receipt,stamp)==wanted
    partial = _group(["A","B"],{"A":q},BEGIN)
    assert partial["total"]==2 and partial["eligible"]==["A"] and partial["missing"]==1
    assert _price(D(".000001")) and _price(10**7) and not _price(10**7+1)
    return len(cases)+2


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    for name,digest in (("Plan.md",PRIOR),("contrast/Plan.md",PLAN),("contrast/Observed.json",RAW)):
        raw=(PAPER/name).read_bytes()
        assert sha256(raw).hexdigest()==digest
    doc=json.loads(raw, parse_float=D)
    assert doc["plan"]==PLAN and doc["research_only"] is True and doc["orders"]==0
    assert doc["inside"] is doc["is_open"] is True and doc["feed"]=="iex" and doc["currency"]=="USD"
    times=[_ns(doc[k]) for k in ("started","clock","checked","news_seen","quote_requested","quote_seen")]
    start,clock,checked,news_seen,requested,seen=times
    assert BEGIN<=start<=clock<=checked<=news_seen<=requested<=seen<END and seen-clock<=30*NS
    assert _ns(doc["since"])==(checked//NS-86400)*NS
    movers=doc["movers"]["gainers"]+doc["movers"]["losers"]
    assert len(doc["movers"]["gainers"])==len(doc["movers"]["losers"])==5
    moved={m["symbol"] for m in movers}
    assert {m["symbol"] for m in movers if m["status"]=="D"}=={"DFLI","INTZ","FFAI"}
    panel=set(REGULAR)|moved
    assert len(panel)==28 and not panel & OUT and sorted(panel|OUT)==doc["symbols"]
    quotes=doc["quote_page"]["quotes"]
    assert set(quotes)<=panel|OUT
    assert all(OPEN <= _ns(quotes[s]["t"]) < CLOSE for s in panel)
    groups={k:_group(names,quotes,seen) for k,names in (("regular",REGULAR),("movers",moved))}
    assert groups["regular"]["eligible"]==["AAPL","AMZN","GOOGL","NVDA"]
    assert groups["movers"]["eligible"]==[] and groups["movers"]["recent_wide"]==["CYCU"]
    assert len(quotes)==31 and all(_test(quotes[s],seen) in ("eligible","wide","stale") for s in panel)
    pubs=doc["news_page"]["news"]
    assert doc["news_page"]["more"] is False and len(pubs)<=50
    ids, tagged, live=set(),set(),[]
    for x in pubs:
        assert type(x["id"]) is int and x["id"]>0 and x["id"] not in ids
        ids.add(x["id"])
        assert x["source"] in ("benzinga","fiscal.ai")
        created,updated=_ns(x["created_at"]),_ns(x["updated_at"])
        assert seen-86400*NS <= created <= updated <= news_seen
        names=panel.intersection(x["symbols"])
        assert len(names)==1
        tagged.update(names)
        if OPEN<=created<CLOSE:
            live.extend(names)
    assert tagged<=set(REGULAR) and live==["MSFT"] and len(pubs)==8
    clocks={k:_group(panel,quotes,t)["eligible"] for k,t in
            (("clock",clock),("checked",checked),("request",requested),("receipt",seen))}
    assert clocks["clock"]==["GOOGL"] and clocks["checked"]==clocks["request"]==clocks["receipt"]
    return dict(groups=groups,returned=len(quotes),excluded=sorted(OUT),tests=_fixtures(),
                sensitivity=_sensitivity(panel,quotes,requested,seen),
                provider_to_receipt_ns=seen-clock,request_duration_ns=seen-requested,
                news_records=len(ids),tagged=sorted(tagged),session=live,
                clocks=clocks,margin_ns={s:5*NS-seen+_ns(quotes[s]["t"]) for s in ("CYCU","GOOGL")})


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
