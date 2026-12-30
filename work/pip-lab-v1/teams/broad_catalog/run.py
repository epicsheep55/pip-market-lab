"""Create-only operator clock. Network is reachable exclusively via one explicit visit."""
import datetime as dt
from pathlib import Path
import os
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import model
from pages import need, Stop, available, encode, parse, digest, fetch, ms

FIRST = int(dt.datetime(2026,12,29,tzinfo=dt.timezone.utc).timestamp()*1000)
WIDTH = 300_000
GAP = 3_600_000
SCHEDULE = "Schedule.json"
HREF = "Data provided by CoinLore https://www.coinlore.com/"
FILES = ("Protocol.md","model.py","pages.py","run.py","outcome.py","tests.py",
         "independent/rules.py","independent/sequence.py","independent/ledger.py")

def clock(slot):
    need(type(slot) is str and re.fullmatch(r"(?:[01][0-9]|2[0-3])[0-5][0-9]",slot),"slot")
    return FIRST + (int(slot[:2])*60+int(slot[2:]))*60_000

def sha(s):
    return type(s) is str and re.fullmatch("[a-f0-9]{64}",s)

def full(name):
    p = HERE/name
    need(p.resolve()==p and p.is_relative_to(HERE),"path")
    return p

def raw(name):
    p = full(name)
    need(p.is_file() and p.stat().st_size <= 8_000_000,"local_file")
    return p.read_bytes()

def save(name,obj):
    blob = encode(obj)
    with full(name).open("xb") as handle:
        handle.write(blob)
        handle.flush()
        os.fsync(handle.fileno())
    need(raw(name)==blob,"disk")
    return digest(blob)

def load(name):
    b = raw(name)
    obj = parse(b)
    need(encode(obj)==b,"encoding")
    return obj,digest(b)

def sources():
    return {name:digest(raw(name)) for name in FILES}

def verify_times(slots,stamp):
    need(type(slots) is list and 2<=len(slots)<=12,"count")
    times = [clock(s) for s in slots]
    need(stamp < times[0] and all(b-a>=GAP for a,b in zip(times,times[1:])), "schedule")
    need(times[-1]+WIDTH+60_000 <= FIRST+24*GAP,"day")

def lock(slots):
    stamp = ms()
    verify_times(slots,stamp)
    need(not any(HERE.glob("Claim-*.json")) and not any(HERE.glob("Visit-*.json")),"occupied")
    return save(SCHEDULE,dict(start_ms=stamp,calendar="2026-12-29 UTC",slots=slots,
                              sources=sources(),attribution=HREF))

def check_read(observed):
    pages = observed["pages"]
    rows = observed["rows"]
    need(type(observed["attempted"]) is int and len(pages)<=observed["attempted"]<=20
         and type(observed["begin"]) is int and type(observed["finish"]) is int,"attempts")
    need(observed["halted"] is not None or observed["attempted"]==len(pages),"halt")
    off = 0
    for i,p in enumerate(pages):
        need(all(type(p[k]) is int for k in ("start","count","total","sent","received","bytes"))
             and all(x is None or type(x) is int for x in (p["next"],p["sync"])), "metadata")
        need(p["total"]>=off+p["count"] and
             ((p["next"] is None)==(p["total"]==off+p["count"])), "total")
        need(p["start"]==100*i and 0<=p["count"]<=100 and sha(p["hash"]) and
             0<p["bytes"]<=524288 and observed["begin"]<=p["sent"]<=p["received"]<=observed["finish"]
             and p["received"]-p["sent"]<=8000, "page")
        need((not i or p["sent"]>=pages[i-1]["received"]+1500) and
             ((p["next"] is None and i==len(pages)-1) or
              (p["count"] == 100 and p["next"]==100*(i+1))),"pagination")
        need(all(row["page"]==i for row in rows[off:off+p["count"]]),"row_order")
        off += p["count"]
    need(len(rows)==off,"rows")
    if not observed["halted"]:
        need(observed["begin"]<=observed["finish"]<=observed["begin"]+58000,"duration")
        need(len(pages)==20 or (len(pages)>0 and pages[-1]["next"] is None),"cutoff")
    complete = not observed["halted"] and available(pages,observed["finish"])
    need(observed["status"]==("complete" if complete else "unknown"),"coverage")
    from independent import rules
    need(observed["screen"]==rules.screen(rows,complete),"independent_screen")
    need(observed["screen"]==model.screen(rows,complete),"ranking")

def history():
    plan,origin = load(SCHEDULE)
    need(plan["sources"]==sources() and plan["attribution"]==HREF and
         plan["calendar"]=="2026-12-29 UTC","source_change")
    slots = plan["slots"]
    verify_times(slots,plan["start_ms"])
    last,stop,head = 0,None,origin
    visits,ids = [],set()
    for s in slots:
        mark_name,obs_name = "Claim-"+s+".json","Visit-"+s+".json"
        if not full(mark_name).exists():
            need(not full(obs_name).exists(),"claim_missing")
            visits.append(None)
            continue
        ids.add(mark_name)
        need(not stop,"after_stop")
        mark,claim = load(mark_name)
        t = mark["at"]
        need(mark["slot"]==s and mark["previous"]==head and mark["schedule"]==origin and
             last+GAP<=t and clock(s)<=t<clock(s)+WIDTH,"chain")
        last = t
        if not full(obs_name).exists():
            stop="claim_without_receipt"
            head=claim
            visits.append(None)
            continue
        ids.add(obs_name)
        obj,head = load(obs_name)
        need(obj["claim"]==claim and obj["slot"]==s and obj["attribution"]==HREF and
             t<=obj["begin"]<clock(s)+WIDTH and obj["schedule"]==origin,"receipt")
        check_read(obj)
        visits.append(obj)
        last = obj["begin"]
        stop = obj["halted"]
    need(ids=={p.name for g in ("Claim-*.json","Visit-*.json") for p in HERE.glob(g)},"unexpected")
    return {"slots":slots,"schedule":origin,"head":head,"last":last,"halted":stop,"visits":visits}

def visit(slot,expected):
    state = history()
    need(state["head"]==expected and not state["halted"],"head_or_halt")
    need(slot in state["slots"] and sha(expected),"slot")
    t = ms()
    need(clock(slot)<=t<clock(slot)+WIDTH-3000 and state["last"]+GAP<=t,"wait_or_missed")
    claim = save("Claim-"+slot+".json",dict(slot=slot,at=t,previous=expected,schedule=state["schedule"]))
    need(t<=ms()<clock(slot)+WIDTH,"late_claim")
    obj = fetch()
    obj.update(slot=slot,schedule=state["schedule"],claim=claim,attribution=HREF)
    new = save("Visit-"+slot+".json",obj)
    check = history()
    need(check["head"]==new,"changed")
    print("head",new,"slot",slot,"attempted",obj["attempted"],"state",obj["status"],"halt",obj["halted"])
    print("source_ms",obj["finish"]-obj["begin"],encode(obj["screen"]).decode().strip())

def status():
    if not full(SCHEDULE).exists():
        print("unlocked",digest(encode(sources())))
        return
    state = history()
    print("schedule",state["schedule"],"head",state["head"],"halt",state["halted"])
    for s,x in zip(state["slots"],state["visits"]):
        print(s,x["status"] if x else "held" if state["halted"] else "missing" if ms()>=clock(s)+WIDTH else "pending")

def isolated():
    need(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
         and sys.version_info[:2]==(3,12),"run_Python_3.12_with_-B_-I_-S")

def main(argv):
    isolated()
    print(HREF)
    if argv==["status"]:
        status()
    elif argv[:1]==["lock"]:
        print("schedule",lock(argv[1:]))
    elif len(argv)==4 and argv[0]=="visit" and argv[3]=="--private-research":
        visit(argv[1],argv[2])
    else:
        raise Stop("status_or_lock_or_explicit_visit_required")

if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except (Stop,OSError,ValueError,KeyError,TypeError) as exc:
        raise SystemExit("No further access. "+(str(exc) if isinstance(exc,Stop) else type(exc).__name__)) from None
