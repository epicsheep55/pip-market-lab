"""Integrity conditions visible in the report. No direct access to price snapshots."""
from datetime import datetime, timezone
from fractions import Fraction as F
import re


S=10**9
ELIGIBLE=frozenset("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
REVIEW=frozenset(["TEVA","VNQ","SPY"])
REASONS=frozenset(("missing","identity","listing or tape","venue","time","future","old","instrument under review",
   "outside regular clock","price or depth","condition unverified","over 5 seconds","over 25 bp","passes screen"))
BEFORE=int(datetime(2026,12,30,17,38,tzinfo=timezone.utc).timestamp())*S
AFTER=BEFORE+900*S


def need(ok,label):
    if not ok: raise ValueError(label)


def timestamp(text):
    pattern=r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})\.([0-9]{9})Z"
    m=re.fullmatch(pattern,text) if type(text) is str else None
    need(m,"unexpected UTC precision")
    at=datetime.strptime(m.group(1),"%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    return int(at.timestamp())*S+int(m.group(2))


def audit(d,batch_start):
    entry,exit_time=[timestamp(d[k]) for k in ("entry","exit")]
    need(BEFORE<=entry<BEFORE+120*S and AFTER<=exit_time<AFTER+120*S,"capture window")
    need(780*S<=exit_time-entry<=1020*S and d["duration_ns"]==exit_time-entry,"receipt separation")
    need(exit_time<=timestamp(batch_start),"batch predates exit")
    picks=d["picks"]
    need(all(s is None or s in ELIGIBLE for s in picks.values()),"ineligible symbol")
    need(picks["tagged"] is None or picks["all"] is not None,"tagged without market")
    reasons=d["exit_counts"]
    passed=d["exit_passed"]
    need(type(reasons) is dict and set(reasons)<=REASONS and
         all(type(val) is int and val>0 for val in reasons.values()) and
         sum(reasons.values())==len(ELIGIBLE|REVIEW)==21,"screen denominator")
    need(type(passed) is list and all(type(s) is str and s in ELIGIBLE for s in passed)
         and len(passed)==len(set(passed))==reasons.get("passes screen",0),"exit list mismatch")
    need(reasons.get("instrument under review",0)<=3 and
         sum(reasons.get(k,0) for k in ("outside regular clock","price or depth","condition unverified",
                    "over 5 seconds","over 25 bp","passes screen"))<=18,"post-review denominator")
    need(d["exit_sha256"]!=d["selection_sha256"],"reused packet")
    open_symbol_reasons={}
    for r in d["rows"]:
        symbol=r["symbol"]
        if r["status"] not in ("illustrative round trip","unpriced exit"):continue
        ask,mid,q=map(F,(r["ask"],r["entry_mid"],r["modeled_shares"]))
        need(0<ask-mid and 20000*(ask-mid)<=25*mid,"entry spread")
        if r["case"]=="large":
            units=(F(3900)*10**6)//ask
            need(q==F(units,10**6) or q.denominator==1,"large lot rounding or displayed cap")
        if r["unpriced"]:
            cause=r["explanation"]
            if symbol in passed:
                need(cause=="check bid size or timing","unknown exit reason")
            else:
                need(cause in reasons and cause not in ("passes screen","instrument under review"),"unrepresented refusal")
                need(open_symbol_reasons.setdefault(symbol,cause)==cause,"conflicting exit reason")
        else:
            need(symbol in passed,"sale without passed quote")
            # The actual exit ask is absent. Its spread bound still constrains the rounded combination.
            minimum=q*(ask-mid)
            upper=minimum+q*F(r["bid"])*F(25,19975)
            need(minimum-F(1,2_000_000)<=F(r["crossing"])<=upper+F(1,2_000_000),
                 "inconsistent spread costs")
    for cause in set(open_symbol_reasons.values()):
        need(sum(v==cause for v in open_symbol_reasons.values())<=reasons[cause],"excess exit refusals")
    return dict(roster=21,selectable=18,passed_exit_count=len(passed),
        entry_time=d["entry"],exit_time=d["exit"],first_seen_before_batch=True,
        symbols_selected=d["picks"],exit_counts=reasons,
        packet_links={k:d[k] for k in ("selection_sha256","exit_sha256")},
        packet_bytes_verified=False,source_quotes_replayed=False,real_sales=0,
        limitations="The reported 21 row statuses include ineligible names. Receipt times and accounting are checked. Raw evidence, source sizes and brokerage activity are outside scope.")
