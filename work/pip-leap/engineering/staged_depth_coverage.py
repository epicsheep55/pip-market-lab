"""Independent staged audit for normalized, explicitly released depth frames.

The caller supplies authenticated manifests and only approved payload bytes.
The manifest must be pinned outside the payload channel. The chain below
checks continuity, not original bank provenance or producer authentication.
Only synthetic fixtures run from the command line. No files or requests are used.
"""
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re


PLAN = tuple(f"{k}{p}" for k in range(1,10) for p in ("a","b"))
ASSETS = ("JUP","RAY","PYTH")
SCALES = dict(JUP=6, RAY=6, PYTH=6, WSOL=9, USDC=6)
KEYS = {f"{a}-{b}":(a,b) for a in ASSETS for b in ("USDC","WSOL")}
KEYS["WSOL-USDC"] = ("WSOL","USDC")
FIELDS = set("ok t0 t1 d0 d1 fee tick spacing sqrt liquidity lower upper usable0 usable1".split())
Q, DEN, PAD = 2**64, 1_000_000, 100_000_000
CAP, MAX64, MAX128 = 723662, 2**64-1, 2**128-1
GENESIS = "STAGED-NORMALIZED-DEPTH-v1"
PHASES = ("entry","immediate","timed")


class Rejected(ValueError):
    pass


def demand(cond, reason):
    if not cond:
        raise Rejected(reason)


def uint(x, hi=MAX64):
    return type(x) is int and 0 <= x <= hi


def digest(b):
    return sha256(b).hexdigest()


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")


def unique(items):
    obj={}
    for k,v in items:
        demand(k not in obj,"duplicate decoded key")
        obj[k]=v
    return obj


def integer(token):
    demand(len(token)<=40 and token!="-0","integer syntax")
    return int(token)


def forbid(_):
    raise Rejected("integer literals only")


def decode(raw):
    demand(type(raw) is bytes and 0<len(raw)<=65536,"raw framing")
    try:
        return json.loads(raw.decode("utf-8","strict"),object_pairs_hook=unique,
                          parse_int=integer,parse_float=forbid,parse_constant=forbid)
    except (UnicodeError,json.JSONDecodeError,RecursionError) as e:
        raise Rejected("unreadable frame") from e


@dataclass(frozen=True)
class Pin:
    slot: str
    disposition: str  # FRAME, MISSED or FAILED from independent release evidence
    receipt_id: str
    length: int
    sha256: str
    first_seen_ms: int | None = None
    published_ms: int | None = None


@dataclass(frozen=True)
class Record:
    pin: Pin
    payload: bytes | None


def verify_record(r):
    p,raw=r.pin,r.payload
    demand(p.slot in PLAN and p.disposition in ("FRAME","MISSED","FAILED"),"unexpected role")
    demand(type(p.receipt_id) is str and p.receipt_id.strip(),"receipt")
    demand(uint(p.length,65536) and type(p.sha256) is str,"pin")
    for moment in (p.first_seen_ms,p.published_ms):
        demand(moment is None or uint(moment),"receipt time")
    if p.first_seen_ms is not None and p.published_ms is not None:
        demand(p.first_seen_ms<=p.published_ms,"release precedes receipt")
    if p.disposition!="FRAME":
        demand(raw is None and p.length==0 and p.sha256=="","invented payload")
        return None
    demand(type(raw) is bytes and len(raw)==p.length and re.fullmatch("[0-9a-f]{64}",p.sha256)
           and digest(raw)==p.sha256,"payload mismatch")
    f=decode(raw)
    demand(type(f) is dict and set(f)=={"slot","bank","clock","rent","pools"}
           and f["slot"]==p.slot,"frame identity")
    for k in ("clock","bank"):
        e=f[k]
        demand(e is None or (uint(e) and e>0),k)
    if f["rent"] is not None:
        demand(p.slot=="1a" and uint(f["rent"]),"rent outside allowed role or invalid")
    if f["clock"] is not None:
        # Only comparable UTC witness times are accepted by this interface.
        for moment in (p.first_seen_ms,p.published_ms):
            demand(moment is None or 1000*f["clock"]<=moment,"source after observation")
    demand(type(f["pools"]) is dict and set(f["pools"])==set(KEYS),"market grid")
    return f


@dataclass(frozen=True)
class Journal:
    """A sequence of immutable slot dispositions. Never backfill a closed label."""
    records: tuple[Record,...] = ()

    def __post_init__(self):
        demand(type(self.records) is tuple and len(self.records)<=len(PLAN),"record roster")
        seen=set()
        for slot,r in zip(PLAN,self.records):
            demand(type(r) is Record and type(r.pin) is Pin and slot==r.pin.slot,"slot order")
            verify_record(r)
            demand(r.pin.receipt_id not in seen,"repeated receipt")
            seen.add(r.pin.receipt_id)

    @property
    def head(self):
        h=GENESIS
        for r in self.records:
            h=digest(canonical([h,asdict(r.pin)]))
        return h

    def append(self,expected_head,manifest,members):
        """Verify a cumulative trusted manifest plus a delta list, never a map."""
        demand(expected_head==self.head,"prior head mismatch")
        demand(type(manifest) in (tuple,list) and all(type(p) is Pin for p in manifest),"manifest")
        demand(type(members) in (tuple,list),"members must retain multiplicity")
        n=len(self.records)
        demand(n<len(manifest)<=len(PLAN),"nothing new or excess")
        demand(tuple(manifest[:n])==tuple(r.pin for r in self.records),"prefix changed")
        demand(tuple(p.slot for p in manifest)==PLAN[:len(manifest)],"missing or repeated label")
        expected=[p.slot for p in manifest[n:] if p.disposition=="FRAME"]
        index={}
        for item in members:
            demand(type(item) in (tuple,list) and len(item)==2,"invalid member")
            name,payload=item
            demand(type(name) is str and name in expected and name not in index,"duplicate or extra member")
            index[name]=payload
        demand(set(index)==set(expected),"missing member")
        incoming=tuple(Record(p,index.get(p.slot)) for p in manifest[n:])
        return Journal(self.records+incoming)


def pool_status(name,p):
    if type(p) is not dict or type(p.get("ok")) is not bool:
        return "MALFORMED_POOL"
    if not p["ok"]:
        if set(p)!={"ok","why"} or type(p["why"]) is not str or not 0<len(p["why"].strip())<=1024:
            return "MALFORMED_POOL"
        return "NO_BANK" if p["why"]=="no bank" else "UNSUPPORTED_POOL"
    if set(p)!=FIELDS or (p["t0"],p["t1"]) not in (KEYS[name],KEYS[name][::-1]):
        return "MALFORMED_POOL"
    for j in "01":
        d=p["d"+j]
        if not uint(d) or d!=SCALES[p["t"+j]] or not uint(p["usable"+j]):
            return "MALFORMED_POOL"
    if not (uint(p["fee"],DEN-1) and uint(p["spacing"],65535) and p["spacing"]>0
            and type(p["tick"]) is int and -(2**31)<=p["tick"]<2**31
            and all(uint(p[k],MAX128) for k in ("lower","upper","sqrt","liquidity"))
            and p["sqrt"]>0 and 0<p["lower"]<p["upper"]):
        return "MALFORMED_POOL"
    return "INPUT_OK"


def classify(record):
    if record is None:
        return "NOT_RELEASED",None,{}
    if record.pin.disposition!="FRAME":
        return record.pin.disposition,None,{}
    f=verify_record(record)
    q={k:pool_status(k,v) for k,v in f["pools"].items()}
    if set(q.values())=={"NO_BANK"}:
        demand(f["clock"] is None and f["bank"] is None and f["rent"] is None,"contradictory no-bank frame")
        return "RELEASED_NO_BANK",f,q
    if f["clock"] is None or f["bank"] is None:
        return "UNVERIFIED_TIME_OR_BANK",f,q
    return "FRAME",f,q


def route(asset,via):
    if via:
        return [("WSOL-USDC","USDC","WSOL"),(asset+"-WSOL","WSOL",asset)]
    return [(asset+"-USDC","USDC",asset)]


def leg(pool,src,quantity):
    """Independent direct-ceiling implementation of a single interior swap."""
    s,L=pool["sqrt"],pool["liquidity"]
    left=pool["lower"]+(pool["lower"]+PAD-1)//PAD
    right=pool["upper"]-(pool["upper"]+PAD-1)//PAD
    if not left<s<right or L==0:
        return None,"NO_SAFE_INTERIOR"
    net=quantity*(DEN-pool["fee"])//DEN
    if net<1:
        return None,"ZERO_NET"
    if pool["t0"]==src:
        denom=L*Q+net*s
        end=(L*Q*s+denom-1)//denom
        out=L*(s-end)//Q
        limit=pool["usable1"]
    else:
        end=s+net*Q//L
        out=L*Q*(end-s)//(end*s)
        limit=pool["usable0"]
    if not left<end<right:
        return None,"END_CLEARANCE"
    if not 1<=out<=limit:
        return None,"ZERO_OUTPUT" if out<=0 else "OUTPUT_UNSUPPORTED"
    return out,"PRICED"


def walk(snapshot,legs,quantity):
    status,row,qualities=snapshot
    if status!="FRAME":
        return None,status
    for name,source,dest in legs:
        if qualities[name]!="INPUT_OK":
            return None,name+"/"+qualities[name]
        p=row["pools"][name]
        demand((source,dest) in ((p["t0"],p["t1"]),(p["t1"],p["t0"])),"path identity")
        quantity,why=leg(p,source,quantity)
        if quantity is None:
            return None,name+"/"+why
    return quantity,"PRICED"


def delay(a,b):
    if b[0]!="FRAME":
        return b[0]
    if a[0]!="FRAME":
        return a[0]
    if b[1]["bank"]<=a[1]["bank"]:
        return "NONINCREASING_BANK"
    elapsed=b[1]["clock"]-a[1]["clock"]
    if elapsed<0:
        return "INVERTED_CLOCK"
    if not 900<=elapsed<=1140:
        return "INVALID_DELAY"
    return "TIME_OK"


def inspect_pair(index,a,b):
    status=delay(a,b)
    table={}
    counts={p:Counter(both=0,direct_only=0,via_only=0,neither=0) for p in PHASES}
    for asset in ASSETS:
        by_path={}
        for role in ("direct","via"):
            path=route(asset,role=="via")
            backward=[(k,y,x) for k,x,y in reversed(path)]
            entry=walk(a,path,CAP)
            if entry[0] is None:
                reason="NOT_RELEASED" if entry[1]=="NOT_RELEASED" else "BLOCKED_ENTRY"
                immediate=(None,reason)
                timed=(None,"NOT_RELEASED" if b[0]=="NOT_RELEASED" else reason)
            else:
                immediate=walk(a,backward,entry[0])
                timed=walk(b,backward,entry[0]) if status=="TIME_OK" else (None,status)
            demand(immediate[0] is None or immediate[0]<CAP,"static bound")
            by_path[role]=dict(zip(PHASES,(entry,immediate,timed)))
        deltas={}
        for phase in PHASES:
            x,y=by_path["direct"][phase][0],by_path["via"][phase][0]
            tag=("both" if y is not None else "direct_only") if x is not None else (
                  "via_only" if y is not None else "neither")
            counts[phase][tag]+=1
            deltas[phase]=y-x if tag=="both" else None
        table[asset]={**by_path,"via_minus_direct_atoms":deltas}
    pending=[p for p in PHASES if a[0]=="NOT_RELEASED" or (p=="timed" and b[0]=="NOT_RELEASED")]
    return {"start":index,"a":a[0],"b":b[0],"timing":status,"cells":table,
            "coverage":{p:None if p in pending else dict(c) for p,c in counts.items()},
            "pending_phases":pending}


def assess(journal):
    demand(type(journal) is Journal,"journal type")
    known={r.pin.slot:r for r in journal.records}
    rows={s:classify(known.get(s)) for s in PLAN}
    releases={s:{"status":st,"pool_status":q} for s,(st,_,q) in rows.items()}
    evaluated=[]
    for i in range(1,10):
        if f"{i}a" not in known:
            continue
        evaluated.append(inspect_pair(i,rows[f"{i}a"],rows[f"{i}b"]))
    priced=0
    settled=0
    for case in evaluated:
        for phase,c in case["coverage"].items():
            if c is not None:
                demand(sum(c.values())==3,"partition")
                settled+=6
                priced+=2*c["both"]+c["direct_only"]+c["via_only"]
    initial=rows["1a"][1]
    return {"head":journal.head,"labels":releases,"closed_labels":len(known),
            "frames":sum(r.pin.disposition=="FRAME" for r in journal.records),
            "reconciled_route_phases":settled,"priced_route_phases":priced,
            "pending_route_phases":162-settled,"pairs":evaluated,
            "first_rent":None if initial is None else initial["rent"]}


def sample(slot,empty=False):
    # Synthetic values and clocks, no release receipts.
    idx=int(slot[0])
    advance=slot[1]=="b"
    pools={}
    for key,(t0,t1) in KEYS.items():
        pools[key]={"ok":False,"why":"no bank"} if empty else dict(
            ok=True,t0=t0,t1=t1,d0=SCALES[t0],d1=SCALES[t1],fee=0,tick=0,spacing=64,
            liquidity=Q,sqrt=Q,lower=Q-Q//500,upper=Q+Q//500,usable0=10**10,usable1=10**10)
    return dict(slot=slot,clock=None if empty else 1_700_000_000+1200*idx+1020*advance,
                bank=None if empty else 400+5*idx+advance,rent=None,pools=pools)


def example_binding(frame):
    raw=canonical(frame)
    slot=frame["slot"]
    return Pin(slot,"FRAME","synthetic-"+slot,len(raw),digest(raw)),(slot,raw)


def extend_fixture(journal,frames):
    pairs=[example_binding(f) for f in frames]
    pins=[r.pin for r in journal.records]+[p for p,_ in pairs]
    return journal.append(journal.head,pins,[m for _,m in pairs])


def self_test():
    from dataclasses import replace
    n=0
    def check(test,why):
        nonlocal n
        if not test:
            raise AssertionError(why)
        n+=1

    def reject(fn,why):
        try:
            fn()
        except Rejected:
            check(True,why)
            return
        raise AssertionError("accepted "+why)

    blank=Journal()
    check(assess(blank)["pending_route_phases"]==162,"blank")
    missing=extend_fixture(blank,[sample("1a",True),sample("1b",True)])
    old=assess(missing)
    check(old["frames"]==2 and old["reconciled_route_phases"]==18 and
          old["priced_route_phases"]==0 and old["first_rent"] is None,"no banks")
    check(old["labels"]["1b"]["status"]=="RELEASED_NO_BANK","not a missing frame")
    check(old["labels"]["2a"]["status"]=="NOT_RELEASED","unseen")
    f,g=sample("2a"),sample("2b")
    start=extend_fixture(missing,[f])
    check(assess(start)["priced_route_phases"]==12 and
          assess(start)["pairs"][1]["coverage"]["timed"] is None,"entry only")
    full=extend_fixture(start,[g])
    r=assess(full)
    check(r["priced_route_phases"]==18 and r["reconciled_route_phases"]==36
          and r["pending_route_phases"]==126,"pair two priced")
    check(r["pairs"][0]==old["pairs"][0] and old==assess(missing),"no retroactive pricing")
    check(r["pairs"][1]["cells"]["JUP"]["direct"]["timed"][0]==723660,"direct")
    check(r["pairs"][1]["cells"]["JUP"]["via"]["timed"][0]==723658,"via")
    pin,member=example_binding(f)
    previous=[x.pin for x in missing.records]
    def try_add(p=pin,items=(member,),prefix=previous,head=missing.head):
        return missing.append(head,prefix+[p],list(items))
    reject(lambda:try_add(items=[member,member]),"duplicate")
    reject(lambda:try_add(items=[("2b",member[1])]),"misnamed")
    reject(lambda:try_add(items=[]),"missing payload")
    reject(lambda:try_add(items=[("2a",member[1]+b" ")]),"byte drift")
    reject(lambda:try_add(prefix=[replace(previous[0],first_seen_ms=8888),previous[1]]),"receipt drift")
    reject(lambda:try_add(head=blank.head),"stale writer")
    reject(lambda:try_add(p=replace(pin,receipt_id=previous[1].receipt_id)),"receipt reuse")
    reject(lambda:try_add(p=replace(pin,first_seen_ms=f["clock"]*1000-1)),"future source")
    reject(lambda:try_add(p=replace(pin,first_seen_ms=f["clock"]*1000+1,
                                    published_ms=f["clock"]*1000)),"publication inversion")
    reject(lambda:extend_fixture(missing,[dict(f,rent=0)]),"misplaced rent")
    reject(lambda:extend_fixture(missing,[g]),"skipped entry")
    reject(lambda:extend_fixture(missing,[sample("1a")]),"reprice closed miss")
    reject(lambda:decode(b'{"rent":0,"\\u0072ent":null}'),"escaped duplicate")
    reject(lambda:decode(b'{"fee":1e0}'),"fractional form")
    for delta in (899,900,1020,1140,1141,-1):
        study=extend_fixture(start,[dict(g,clock=f["clock"]+delta)])
        result=assess(study)["pairs"][1]
        check(result["coverage"]["timed"]["both"]==(3 if 900<=delta<=1140 else 0),"lag edge")
    same=extend_fixture(start,[dict(g,bank=f["bank"])])
    check(assess(same)["pairs"][1]["timing"]=="NONINCREASING_BANK","same bank")
    absent=extend_fixture(start,[dict(g,clock=None)])
    check(assess(absent)["pairs"][1]["timing"]=="UNVERIFIED_TIME_OR_BANK","unsupported clock")

    bridge=sample("2b")
    bridge["pools"]["WSOL-USDC"]={"ok":False,"why":"bridge unavailable"}
    partial=assess(extend_fixture(start,[bridge]))
    check(partial["priced_route_phases"]==15 and
          partial["pairs"][1]["coverage"]["timed"]["direct_only"]==3,"bridge fanout")
    local=sample("2b")
    local["pools"]["RAY-USDC"]["fee"]=False
    bad=assess(extend_fixture(start,[local]))
    check(bad["priced_route_phases"]==17 and
          bad["labels"]["2b"]["pool_status"]["RAY-USDC"]=="MALFORMED_POOL","typed pool fault")
    vault=sample("2a")
    vault["pools"]["RAY-USDC"]["usable1"]=1
    pair=assess(extend_fixture(missing,[vault,g]))["pairs"][1]
    check(pair["coverage"]["immediate"]["via_only"]==1 and
          pair["coverage"]["timed"]["both"]==3,"immediate does not gate timed")
    for state in ("MISSED","FAILED"):
        no_payload=Pin("2a",state,"synthetic-2a",0,"")
        z=assess(try_add(p=no_payload,items=[]))
        check(z["labels"]["2a"]["status"]==state and z["frames"]==2,"explicit disposition")
    all_samples=extend_fixture(full,[sample(k) for k in PLAN[4:]])
    result=assess(all_samples)
    check(result["reconciled_route_phases"]==162 and result["pending_route_phases"]==0
          and result["priced_route_phases"]==144,"full synthetic support")
    return {"scope":"synthetic fixtures only","checks":n,
            "unavailable_start_phases":old["reconciled_route_phases"],
            "supported_after_one_unavailable_and_one_valid":r["priced_route_phases"]}


if __name__=="__main__":
    print(json.dumps(self_test(),sort_keys=True))
