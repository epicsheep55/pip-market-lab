"""Independently validate normalized, scheduled in-memory records. No network or file IO."""
import datetime
import re
from .rules import screen, require

DAY = datetime.date(2026,12,29)

def stamp(slot):
    require(type(slot) is str and re.fullmatch(r"[0-9]{4}",slot),"HHMM")
    local = datetime.time(int(slot[:2]),int(slot[2:]),tzinfo=datetime.UTC)
    return int(datetime.datetime.combine(DAY,local).timestamp())*1000

def integer(value):
    return type(value) is int

def page_times(p, first, final, previous):
    require(all(integer(p[k]) for k in ("sent","received")),"nonintegral time")
    a,b = p["sent"],p["received"]
    require(first<=a<=b<=final and b-a<=8000,"response timing")
    if previous:
        require(a>=max(previous["sent"]+1500, previous["received"]), "overlap or polling")
    t = p["sync"]
    require(t is None or integer(t),"invalid sync")
    return t is not None and final-t<=600000 and t-b<=30000

def audit_visit(slot,obs):
    require(obs["slot"]==slot,"wrong clock")
    a,b = obs["begin"],obs["finish"]
    require(integer(a) and integer(b) and stamp(slot)<=a<stamp(slot)+300000 and a<=b,"visit age")
    stop = obs["halted"]
    require(stop is None or (type(stop) is str and stop),"invalid hold")
    reqs,pp,rows = obs["attempted"],obs["pages"],obs["rows"]
    require(type(pp) is list and type(rows) is list and integer(reqs),"receipt types")
    require(len(pp)<=reqs<=min(20,len(pp)+int(bool(stop))),"read count")
    if stop is None:
        require(b-a<=58000 and reqs>0,"duration")
        require(len(pp)==20 or pp[-1]["next"] is None,"truncated schedule")
    fresh=True
    expected_total=0
    prior=None
    for j,p in enumerate(pp):
        require(type(p["hash"])is str and re.fullmatch(r"[0-9a-f]{64}",p["hash"]),"digest format")
        require(integer(p["bytes"]) and 1<=p["bytes"]<=524288,"size")
        require(all(integer(p[k]) for k in ("start","count","total")),"record types")
        require(p["start"]==j*100 and 0<=p["count"]<=100,"offset")
        end=p["start"]+p["count"]
        require(p["total"]>=end,"count")
        if p["total"]>end:
            require(p["count"]==100 and integer(p["next"]) and p["next"]==end,"page continuation")
        else:
            require(p["next"] is None and j==len(pp)-1,"advance after end")
        fresh=page_times(p,a,b,prior) and fresh
        prior=p
        expected_total+=p["count"]
    require(expected_total==len(rows) and all(r["page"]==n//100 for n,r in enumerate(rows)),"rows")
    complete=stop is None and len(rows)==2000 and fresh
    require(obs["status"]==("complete" if complete else "unknown"),"coverage")
    require(screen(rows,complete)==obs["screen"],"ranking")
    return complete

def review(state):
    """Returns readiness by scheduled slot. Source graph and file digests belong to the operator."""
    slots, raw = state["slots"], state["visits"]
    require(type(slots) is list and type(raw) is list and len(slots)==len(raw),"count")
    require(2<=len(slots)<=12,"duration")
    target=[stamp(x) for x in slots]
    require(all(a+3600000<=b for a,b in zip(target,target[1:])),"scheduled overlap")
    require(target[-1]+360000<=stamp("0000")+86400000,"end of day")
    held = last = None
    result=[]
    for slot,obs in zip(slots,raw,strict=True):
        if obs is None:
            result.append(False)
            continue
        require(held is None,"later observation after halt")
        valid=audit_visit(slot,obs)
        require(last is None or obs["begin"]>=last+3600000,"actual overlap")
        last=obs["begin"]
        held=obs["halted"]
        result.append(valid)
    if held is not None:
        require(state["halted"]==held,"hold marker")
    elif state["halted"] is not None:
        require(state["halted"]=="claim_without_receipt" and raw[-1] is None,"interruption")
    return tuple(result)
