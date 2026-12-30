"""Synthetic mixed cohorts, actual price subsets and pre-quote cut changes."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json


def need(value):
    if not value:
        raise AssertionError("synthetic chronology result")


def example(files):
    return tuple(json.loads(files[name]) for name in ("Research.json","Observations.json","Detail.json"))


def recalc(d):
    for k in ("price","entry","sale"):
        n = sum(x["kind"] == k for x in d["requests"])
        for key,field in ((k,"counts"),(k+"_200","statuses")):
            if n:
                d[field][key] = n
            else:
                d[field].pop(key,None)


def held(slot, coin, pool, status):
    row = dict(slot=slot,coin=coin,pool=pool,amount=400000,selected=True,started=False,
               attempt=None,preflight=None if status == "repeat" else False)
    info = dict(position=12,slot=slot,measures=None,dispatches=0,entry_bps=None,sale_bps=None,
                fresh_all=False,entry_ok_us=None,entry_ok_ns=None,entry_minimum=None,finish_us=None)
    flags = {} if status == "repeat" else dict(report=True,safety=False,mint=False,macro=False,
        migration=False,adverse=False,tape_checked=False,rate=False,usd_mark=False)
    features = dict(liquidity_usd=45000.,whale_wallets=None,btc_change_pct=None,
                    sol_change_pct=None,volatility_pct=None)
    diag = dict(position=12,slot=slot,flags=flags,features=features,method=None,bps=None,
                reason=status,rug=[],target_8=400000,target_10=500000,gas_micro=30000)
    return row,info,diag


def mixed(base):
    # Held new slot 1, old coin on new pool 2, priced and assigned slot 3.
    r,o,d = deepcopy(base)
    c = o["cycles"][-1]
    x = c["rows"][0]
    x.update(slot=3,coin=13,pool=14)
    d["details"][-1]["slot"] = d["diagnostics"][-1]["slot"] = 3
    for slot, coin, pool, why in ((2,1,13,"repeat"),(1,12,12,"safety_refused")):
        a,b,z = held(slot,coin,pool,why)
        c["rows"].insert(0,a)
        d["details"].insert(11,b)
        d["diagnostics"].insert(11,z)
    c["assigned_slots"] = [3]
    d["screens"][-1]["health"].update(leads=3,priced=3,ranked=3,slots="1,2,3",selected=3)
    d["requests"][-3].update(slots=[1,3],recipient_slots=[3])
    for e in d["requests"][-2:]:
        e["slot"] = 3
    return r,o,d


def two(base):
    # Two nominations in one cohort. The latter makes only an entry call.
    r,o,d = mixed(base)
    c = o["cycles"][-1]
    c["rows"][-1], c["rows"][0] = c["rows"][0],c["rows"][-1]
    c["rows"][0].update(slot=1,coin=12,pool=12)
    c["rows"][-1].update(slot=3,coin=13,pool=14,amount=600000,preflight=True,attempt=dict(
        method="order",bps=74,amount=600000,event="entry_refused",reason="entry_impact"))
    c["assigned_slots"] = [1,3]
    for k in ("details","diagnostics"):
        d[k][-3] = deepcopy(d[k][-1])
        d[k][-3]["slot"] = 1
    d["requests"][-3]["recipient_slots"] = [1,3]
    for e in d["requests"][-2:]:
        e["slot"] = 1
    req = deepcopy(d["requests"][-2])
    req["slot"] = 3
    for k in ("us","send_us"):
        req[k] += 5_000_000
    for k in ("ns","send_ns","send_wall_ns"):
        req[k] += 5_000_000_000
    d["requests"].append(req)
    rec = d["details"][-1]
    rec.update(dispatches=1,prepared_starts=1,measures=None,fresh_all=False,sale_bps=None,
               entry_ok_us=None,entry_ok_ns=None,finish_us=req["us"]+200000,finish_ns=req["ns"]+200000000)
    del rec["amounts"]["sale"]
    shift = 3_000_000_000
    c["review_us"] += shift//1000
    c["review_ns"] += shift
    for key in ("batch_review","batch_publish"):
        c[key] = [t+shift for t in c[key]]
    for i in (-1,-3):
        d["details"][i]["review_ns"] = c["review_ns"]
    rec["amounts"]["entry"][1] += 10000
    rec["amounts"]["entry"][2] += 9926
    rec["entry_minimum"] += 9926
    recalc(d)
    return r,o,d


def nosend(base):
    r,o,d = deepcopy(base)
    row = o["cycles"][-1]["rows"][0]
    row["attempt"] = dict(method="order",bps=74,amount=600000,event="entry_refused",reason="entry_unavailable")
    d["details"][-1].update(measures=None,dispatches=0,prepared_starts=1,entry_bps=None,sale_bps=None,
          amounts={},entry_ok_us=None,entry_ok_ns=None,entry_minimum=None,fresh_all=False)
    d["requests"] = d["requests"][:-2]
    recalc(d)
    d.update(guard={"scope_or_time":1},halt={"position":12,"reason":"guard_closed"})
    return r,o,d


def check(audit,fixture,seal,encode):
    files, release = fixture()
    base = example(files)
    stats = Counter()

    def run(data,key,ok=True,*,seals=None):
        packet = data if type(data) is dict else seal(*data)
        out = audit(packet, release, seals=seals)
        if out["ok"] is not ok:
            raise AssertionError((key,out["errors"]))
        stats[key] += 1
        return out.get("counts",{})

    s = run(mixed(base),"mixed")
    need((s["assignments"],s["first_appearances"],s["repeats"],s["price_recipients"]) == (12,13,1,12))
    s = run(two(base),"two_assignments")
    need((s["assignments"],s["entry"],s["sale"],s["pair_records"],s["failures"]) == (13,13,12,12,1))
    x = nosend(base)
    s = run(x,"guarded_preparation")
    need(s["assignments"] == 12 and s["entry"] == 11 and s["blocked_preparations"] == 1)
    x[2]["details"][-1]["dispatches"] = 1
    run(x,"reset_guard",False)
    x = nosend(base)
    x[1]["cycles"][-1]["rows"][0]["attempt"] = None
    x[2]["details"][-1] = dict(position=12,slot=1,dispatches=0,measures=None,fresh_all=False)
    s = run(x,"assigned_without_result")
    need(s["assignments"] == 12 and s["interrupted_assignments"] == 1)

    for status in ("noncanonical_pool","creator_missing","report_missing","safety_refused",
                   "client_refused","duplicate_mint","prior_refusal","batch_in_progress",
                   "issuer_warning","issuer_scope_unknown","issuer_alias_unresolved","adverse_warning"):
        x = mixed(base)
        d = x[2]
        d["diagnostics"][-3]["reason"] = status
        run(x,"held")
        d["requests"][-3]["recipient_slots"] = [1,3]
        run(x,"early_price",False)
    # A later refusal can be reached after the price response.
    x = mixed(base)
    d = x[2]
    d["requests"][-3]["recipient_slots"] = [1,3]
    d["diagnostics"][-3]["flags"]["mint"] = True
    run(x,"late_safety")
    d["diagnostics"][-3].update(reason="unsupported_amount",flags=deepcopy(d["diagnostics"][-1]["flags"]))
    run(x,"unsupported")
    d["diagnostics"][-3].update(target_8=800000,target_10=1000000)
    x[1]["cycles"][-1]["rows"][0]["amount"] = 800000
    run(x,"unsupported")
    for key,value in (("recipient_slots",[2,3]),("recipient_slots",[1]),("slots",[1,2,3]),
                      ("slots",[3,1]),("recipient_slots",[3,3]),("recipient_slots",[])):
        x = mixed(base)
        x[2]["requests"][-3][key] = value
        run(x,"price_mismatch",False)
    for name in ("entry","sale"):
        x = mixed(base)
        next(r for r in x[2]["requests"] if r["position"]==12 and r["kind"] == name)["slot"] = 2
        run(x,"repeat_dispatch",False)

    # A refused first call cannot be submitted through a different slot.
    x = two(base)
    x[2]["requests"][-1]["slot"] = 2
    run(x,"repeat_dispatch",False)
    for side in ("enrolled_us","enrolled_ns"):
        x = two(base)
        x[1]["cycles"][-1][side] = x[2]["requests"][-3][side[-2:]]+1
        run(x,"late_enrollment",False)
    # Change the first finish to a point after the second dispatch.
    x = two(base)
    d = x[2]
    prev = d["details"][-3]
    entry2 = d["requests"][-1]
    prev.update(finish_us=entry2["us"]+1,finish_ns=entry2["ns"]+1000)
    a = x[1]["cycles"][-1]["rows"][0]["attempt"]
    a.update(finish_us=prev["finish_us"],batch_us=prev["finish_us"]-a["begin_us"],
             pair_us=prev["finish_us"]-a["buy_us"])
    run(x,"overlap",False)
    # Two events that appear 2.125 seconds apart at microsecond precision.
    x = mixed(base)
    q,e = x[2]["requests"][-3:-1]
    q.update(us=e["us"]-2125000,send_us=e["us"]-2125000,ns=e["ns"]-2125000000,
             send_ns=e["ns"]-2125000000,send_wall_ns=e["send_wall_ns"]-2125000000)
    run(x,"threshold")
    q["send_wall_ns"] += 1
    run(x,"below_threshold",False)
    # A forged cut is still invalid when the final digest is recomputed.
    for section, key, value in (("original","amount",750000),("original","coin",1),
                                ("original","preflight",1),("original","started",True),
                                ("original","attempt",{}),("inputs","target_8",400000),
                                ("inputs","target_10",600000),("inputs","reason","repeat"),
                                ("inputs","gas_micro",1),("inputs","features",{}),
                                ("inputs","slot",2),("inputs","method","build"),("inputs","bps",75)):
        packet = files.copy()
        cut = json.loads(packet["Cut12.json"])
        cut["original"][0][section][key] = value
        raw = encode(cut)
        packet["Cut12.json"] = raw
        detail = json.loads(packet["Detail.json"])
        detail["cuts"][-1]["digest"] = sha256(raw).hexdigest()
        packet["Detail.json"] = encode(detail)
        run(packet,"cut_contradiction",False)
    x = deepcopy(base)
    x[2]["diagnostics"][-1]["gas_micro"] += 1
    run(x,"rewritten_inputs")
    run(x,"independent_seals",False,seals={k:sha256(v).hexdigest() for k,v in files.items()})
    # Unknown screen stores unresolved capacity separately from known, unassigned originals.
    x = deepcopy(base)
    c,d = x[1]["cycles"][-1], x[2]
    c.clear()
    c.update(position=12,rows=None,screen_us=None,review_us=None)
    d["requests"] = d["requests"][:-3]
    d["diagnostics"].pop()
    d["details"].pop()
    recalc(d)
    d["halt"] = dict(position=12,reason="unknown_screen")
    d["screens"][-1].update(ranking_unresolved=True,unresolved_slots=[2,3],
                             unassigned_observations=[dict(slot=1,coin=12,pool=12)])
    d["screens"][-1]["health"].update(state="partial",invalid=1)
    gap = run(x,"unresolved")
    need(gap["unresolved_capacity"] == 2 and gap["unassigned_originals"] == 1 and gap["cuts"] == 11)
    d["screens"][-1]["unresolved_slots"] = [1,2,3]
    run(x,"unresolved_contradiction",False)
    return dict(sorted(stats.items()))
