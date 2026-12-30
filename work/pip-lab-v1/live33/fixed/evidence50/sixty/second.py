"""Independent read-only check of six supplied, anonymous UTF-8 records."""
from collections import Counter, defaultdict
from hashlib import sha256
from math import isfinite
from pathlib import Path
from runpy import run_path
import json
import re

HERE = Path(__file__).resolve().parent
PLAN = "700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860"
AMOUNT = 600000
REQUIRED = ("report","mint","usd_mark","rate","safety","migration","recent_sale","tape_checked","macro")
NEGATIVE = {"entry_refused","sale_refused","aborted","unsupported","invalid"}
STATUS = ("success","failure","late","missing","unverified")
targets=run_path(str(HERE/"critic/check.py"))["targets"]
receipt=run_path(str(HERE/"receipt.py"))


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(x):
    return type(x) is int and 0 <= x < 2**64


def decode(raw):
    def unique(items):
        obj = dict(items)
        need(len(items)==len(obj),"duplicate key")
        return obj
    def floating(token):
        x=float(token)
        need(isfinite(x),"nonfinite number")
        return x
    need(type(raw) is bytes,"expected bytes")
    return json.loads(raw.decode("utf8"),object_pairs_hook=unique,parse_float=floating,parse_constant=floating)


def canonical(obj):
    return json.dumps(obj,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(",",":")).encode("ascii")


def register(reg,obs,detail):
    need(type(reg.get("synthetic",False)) is bool,"study origin")
    need(reg["plan"]==PLAN and reg["scheduled"]==["Order"]*12,"registration")
    need(number(reg["first"]) and reg["first"]==1 and number(reg["network_retries"])
         and reg["network_retries"]==0 and detail["authorization"] is False,"release")
    lo,hi=obs["start_us"],obs["until_us"]
    need(number(lo) and number(hi) and number(reg["sealed_us"]) and reg["sealed_us"]<lo
         and reg["start_us"]==lo and reg["until_us"]==hi and hi-lo==900_000_000,"window")
    for name,cash,equity,funded,mode in (("profile",7.4,8.,True,"balance_no_pause"),
                                          ("transport",10.,10.,False,"fixed")):
        book=reg[name]
        need((book["cash"],book["equity"],book["risk_mode"],book["budget"])==(cash,equity,mode,10.)
             and book["funded"] is funded and book["reference_only"] is True
             and book["positions"]==[] and book["stale"]==[] and book["halt_until"]==0
             and all(book[k] is False for k in ("armed","connected","authorized","pending")),name)
    b=reg["profile"]
    need(b["capital"]==8. and b["capital_exact"]=="8.00" and b["halt_policy"]=="no_pause","capital")


def key(row):
    p,s=row["position"],row["slot"]
    need(number(p) and number(s) and 1<=p<=12 and 0<=s<=3,"position or slot")
    return p,s


def index(rows):
    result={}
    for row in rows:
        k=key(row)
        need(k[1]>0 and k not in result,"duplicate detail")
        result[k]=row
    return result


def dispatches(requests):
    calls=defaultdict(list)
    last=None
    sent=None
    latest={}
    for row in requests:
        k=key(row)
        kind=row["kind"]
        t=row["us"],row["ns"]
        need(all(number(x) for x in t),"clock")
        actual=row["send_wall_ns"],row["send_ns"]
        need(all(number(x) for x in actual) and actual[0]//1000==row["send_us"]
             and receipt["dispatch_ok"](row),"effective clock")
        if last is not None:
            need(t[0]-last[0]>=2_125_000 and t[1]-last[1]>=2_125_000_000,"Jupiter pacing")
            need(min(actual[i]-sent[i] for i in (0,1))>=2_125_000_000,"effective spacing")
        last=t
        sent=actual
        need(k[1]>=latest.get(k[0],0),"requests not in original slot order")
        latest[k[0]]=k[1]
        if kind=="price":
            need(k[1]==0,"price tagged as leg")
            continue
        legs=calls[k]
        need(k[1]>0 and len(legs)<2 and kind==("sale" if legs else "entry"),"leg order")
        legs.append(t)
    return calls


def target_ok(row,info):
    if not info or "features" not in info:
        return False
    try:
        native,reference=targets(info["features"])
    except (TypeError,ValueError):
        return False
    return (number(info.get("target_8")) and number(info.get("target_10"))
            and row["amount"]==native==info["target_8"] and reference==info["target_10"])


def pair_check(c,attempt,record,calls,info):
    """Return success only for the complete posted proof in the original two clocks."""
    if (len(calls)!=2 or not number(record.get("dispatches")) or record.get("dispatches")!=2 or not record.get("measures")
        or record.get("entry_bps") is None or record.get("sale_bps") is None):
        return "unverified","incomplete_pair"
    if any(type(record[k]) is not int or record[k]!=74 for k in ("entry_bps","sale_bps")):
        return "failure","reported_slippage"
    if any(attempt.get(k) is not True for k in ("exact_lot","checks_ok")):
        return "unverified","review_or_lot"
    if attempt.get("fresh_now") is not True or record.get("fresh_all") is not True:
        return "late","stale_or_unproved"
    flags=info.get("flags",{})
    if (info.get("reason")!="assigned" or type(flags) is not dict or not all(flags.get(k) is True for k in REQUIRED)
        or flags.get("adverse") is not False or info.get("rug")!=[]):
        return "unverified","screen"
    try:
        ticks=[(c["screen_us"],c["screen_ns"]),(attempt["begin_us"],record["begin_ns"])]
        current=AMOUNT
        for n,leg in enumerate(("entry","sale")):
            detail=record["measures"][leg]
            amount,nominal,minimum=(detail[k] for k in ("amount","nominal","minimum"))
            if (not all(number(v) and v>0 for v in (amount,nominal,minimum)) or amount!=current
                or minimum>nominal or abs(minimum*10000-nominal*9926)>=10000 or minimum*10000<nominal*9925):
                return "failure","amount_or_minimum"
            current=minimum
            t=detail["dispatch_us"],detail["dispatch_ns"]
            start=attempt[("buy_us","sale_us")[n]]
            if t!=calls[n] or not number(start) or t[0]!=start:
                return "failure","dispatch_mismatch"
            ticks.extend([t,(detail["receipt_us"],detail["receipt_ns"])])
        if not number(attempt["minimum"]) or current!=attempt["minimum"]:
            return "failure","minimum_mismatch"
        ticks.extend([(attempt["finish_us"],record["finish_ns"]),(c["review_us"],record["review_ns"])])
        if (not all(number(v) for t in ticks for v in t) or c["review_ns"]!=record["review_ns"]
            or any(any(a[j]>b[j] for j in (0,1)) for a,b in zip(ticks,ticks[1:]))):
            return "failure","clock_order"
        def elapsed(a,b):
            return max((ticks[b][0]-ticks[a][0])*1000,ticks[b][1]-ticks[a][1])
        for i,k in ((1,"batch_us"),(2,"pair_us")):
            if not number(attempt[k]) or (ticks[6][1]-ticks[i][1])//1000!=attempt[k]:
                return "failure","elapsed_mismatch"
        if (elapsed(0,7)>=30_000_000_000 or elapsed(1,6)>=20_000_000_000
            or elapsed(2,6)>12_000_000_000):
            return "late","clock_limit"
    except (TypeError,KeyError):
        return "unverified","missing_proof"
    return "success","verified_summary"


def label(text):
    return text if type(text) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,63}",text) else "unknown"


def decision(c,row,record,calls,info):
    a=row.get("attempt")
    if a is None:
        return "missing","absent"
    if type(a) is not dict or (a.get("method"),a.get("bps"),a.get("amount"))!=("order",74,AMOUNT) or (
            type(a.get("bps")) is not int or not number(a.get("amount"))):
        return "failure","substitution"
    if type(a.get("event")) is not str:
        return "unverified","missing_event"
    if a.get("event") in NEGATIVE:
        return "failure",label(a.get("reason"))
    if a.get("event") in ("timeout","expired"):
        return "late",label(a.get("reason"))
    if a.get("event")!="pair" or a.get("reason")!="observed" or not record:
        return "unverified","missing_result"
    if not target_ok(row,info):
        return "unverified","native_plan"
    return pair_check(c,a,record,calls,info)


def summarize(items):
    totals=Counter(x["status"] for x in items)
    return dict(assigned=len(items),status={k:totals[k] for k in STATUS},
                availability=[totals["success"],len(items)] if items else None,
                reasons=dict(Counter(x["reason"] for x in items)))

def calculate(research, observations, detail, rounds, cuts):
    """Supply exact registration, observation, detail, ordered rounds and ordered cut files."""
    ledger = run_path(str(HERE/"controls/ledger.py"))
    r,o,d=map(decode,(research,observations,detail))
    register(r,o,d)
    need(type(rounds) is list and len(rounds)==3,"three rounds")
    blocks=list(map(decode,rounds))
    for block, raw in zip(blocks,rounds,strict=True):
        need(ledger["_wire"](block)==raw,"noncanonical round")
    order=ledger["check"](o,d,blocks,sha256(research).hexdigest())
    cut_reader=run_path(str(HERE/"controls/cuts.py"))
    need(type(cuts) is list and len(cuts)==len(d["cuts"]),"original cut count")
    for raw,meta in zip(cuts,d["cuts"],strict=True):
        need(sha256(raw).hexdigest()==meta["digest"],"cut file")
    cut_info=cut_reader["check_cuts"](o,d,sha256(research).hexdigest(),list(map(decode,cuts)))
    first={tuple(k) for k in order["first"]}
    repeat={tuple(k) for k in order["repeat"]}
    aux=index(d["details"])
    diagnostics=index(d["diagnostics"])
    calls=dispatches(d["requests"])
    rows={}
    for c in o["cycles"]:
        pos=c["position"]
        observed=c["rows"]
        if observed is None and len(d["screens"])>=pos:
            observed=d["screens"][pos-1].get("interrupted_known_rows")
        for k,row in enumerate(observed or [],1):
            rows[(pos,k)]=row
    need(set(aux)<=set(rows) and set(diagnostics)<=set(rows),"unknown detail position")
    # Assignment is frozen from the original row, before any attempt or price is interpreted.
    assigned=[]
    states=Counter()
    holds=Counter()
    tiers=Counter()
    first_tiers=Counter()
    gaps=[]
    for k,row in rows.items():
        amount=row["amount"]
        need(number(amount) and amount in (400000,600000,800000),"non-native amount")
        need(row["selected"] is True and row["started"] is False,"prior attempt or selection")
        ready=row["preflight"]
        need(type(ready) is bool or ready is None,"preflight type")
        tiers[str(amount)]+=1
        info=diagnostics.get(k)
        if not target_ok(row,info):
            gaps.append(list(k))
        if k in first:
            first_tiers[str(amount)]+=1
        if ready is True:
            need(k in first and amount==AMOUNT,"unsupported or repeated assignment")
            assigned.append(k)
            states["assigned"]+=1
        else:
            need((info or {}).get("reason")!="assigned" and not aux.get(k,{}).get("dispatches"),
                 "conflicting enrollment")
            state="repeat" if k in repeat else ("unresolved" if k not in first else
                  ("preflight_unknown" if ready is None else "held"))
            states[state]+=1
            holds[label((info or {}).get("reason"))]+=1
            need(row["attempt"] is None and not calls.get(k),"attempt outside enrollment")
    need(set(calls)<=set(assigned),"orphan dispatch")
    # The common pricing queue is shared even if an earlier assignment was refused.
    origins=defaultdict(set)
    for k,a in aux.items():
        if number(a.get("begin_ns")):
            origins[k[0]].add(a["begin_ns"])
    decisions=[]
    observations_by_round=[]
    for k in assigned:
        row=rows[k]
        c=o["cycles"][k[0]-1]
        log=aux.get(k,{})
        info=diagnostics.get(k)
        events=calls.get(k,[])
        status,why=decision(c,row,log,events,info)
        if status=="success":
            if (len(origins[k[0]])!=1 or k[0] in order["missing"] or k[0] in order["late"]
                or k[0]>cut_info["verified"]):
                status,why="unverified","queue_or_position"
            else:
                status,why=receipt["verify"](c,row,info,log,d["requests"])
        attempt=row["attempt"] if type(row["attempt"]) is dict else {}
        record=dict(position=k[0],slot=k[1],status=status,reason=why,dispatches=len(events),
                    event=label(attempt.get("event")),
                    bps=[log.get("entry_bps"),log.get("sale_bps")])
        if status=="success":
            back=row["attempt"]["minimum"]
            record.update(minimum=back,gross=[back,AMOUNT],
                          illustrative_par_net_after_two_2cent_fees=back-40000)
        decisions.append(record)
    for i in range(3):
        lo=4*i+1
        observations_by_round.append(dict(round=i+1,first_position=lo,last_position=lo+3,
            **summarize([x for x in decisions if lo<=x["position"]<lo+4])))
    return dict(scope="Nominal 60-cent public research only",synthetic=r.get("synthetic",False),ledger=order,cuts=cut_info,
                hashes={n:sha256(raw).hexdigest() for n,raw in zip(
                    ["Research","Observations","Detail","Round1","Round2","Round3"],
                    [research,observations,detail,*rounds],strict=True)},
                all_sizes=dict(tiers),first_sizes=dict(first_tiers),row_states=dict(states),
                unassigned_reasons=dict(holds),unproved_targets=gaps,details=decisions,
                requests=dict(Counter(x["kind"] for x in d["requests"])),
                halt=d["halt"],rounds=observations_by_round,**summarize(decisions),
                credit=0,market=[1,4],fresh_sales=[0,100],funded_result=None,
                actual_fees=None,actual_profit=None,live_authority=False)
