"""PIP-190 critic. Direct input reconstruction and ledger validation, Python 3.12."""
from collections import Counter
from datetime import datetime, UTC
from pathlib import Path
from typing import NamedTuple
import calendar
import csv
import gzip
import hashlib
import io
import json
import math
import struct
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LAB = HERE.parents[2]
ARCHIVE = LAB.parent/"pip-leap"/"architecture"
SOLANA = LAB/"teams"/"tape"/"output"
BTC = LAB.parent/"pip-eight-evidence"/"macro-archive"
PIN = "6c235f328f5954a8e84b5242982308a461bc1ec4d3e209d3e657f4226a935657"
TAPE = struct.Struct("<7d")
HOUR = 3600
P = 620000
START = 8000000
SYMBOLS = dict(majors="BNBUSDT BTCUSDT ETHUSDT SOLUSDT TAOUSDT XRPUSDT ZECUSDT".split(),
               solana="BONKUSDC JUPUSDC ORCAUSDC PYTHUSDC RAYUSDC SOLUSDC WIFUSDC".split())
PERIODS = dict(majors=("2025-08","2026-02","2026-08"),
               solana=("2025-12","2026-06","2026-12"))


class Sale(NamedTuple):
    d: int
    symbol: str
    at: int
    reason: str
    entry_open: float
    sale_open: float
    ratio: float


def require(valid, text):
    if not valid:
        raise ValueError(text)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(path, expected=None):
    require(path.is_file() and not path.is_symlink(), "missing or linked "+path.name)
    data = path.read_bytes()
    if expected is not None:
        require(sha(data)==expected, "incorrect hash "+path.name)
    return data


def canonical(data):
    return (json.dumps(data,ensure_ascii=True,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode("ascii")


def save(name, data):
    dest = HERE/name
    require(dest.parent==HERE and dest.resolve()==dest, "bad destination")
    blob = canonical(data)
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(blob)
    require(checked(dest)==blob, "retained file differs "+name)
    return sha(blob)


def stamp(month):
    return int(datetime.fromisoformat(month+"-01").replace(tzinfo=UTC).timestamp())


def authenticate():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and __debug__ and sys.float_info.radix==2 and
            sys.float_info.mant_dig==53 and sys.float_info.rounds==1,"use Python 3.12 -B -I -S")
    freeze = json.loads(checked(ROOT/"Freeze.json",PIN))
    require(freeze["task"]=="PIP-190","wrong project")
    for file,pin in freeze["design"].items():
        checked(ROOT/file,pin)
    pins = freeze["lab"]
    for file,pin in pins.items():
        checked(LAB/file,pin)
    old = json.loads(checked(LAB/"teams/skip_ceiling/Receipt.json"))
    agreement = json.loads(checked(LAB/"teams/skip_ceiling/review/Agreement.json"))["bound"]
    require(old["results"]==pins["teams/skip_ceiling/Bounds.json"]==agreement["lead"]==agreement["independent"]
            and old["seal"]==pins["teams/skip_ceiling/Seal.json"],"previous receipt")
    receipt = json.loads(checked(LAB/"run01/receipt.json"))
    require(receipt["plan"]==pins["protocol.json"] and receipt["digest"]==pins["run01/outcomes.json"]
            and {x["worker"] for x in receipt["records"]}==set(range(1,13)),"round receipt")
    for row in receipt["records"]:
        require(pins["run01/arm-%02d.json"%row["worker"]]==row["sha"],"worker receipt")
    proto = json.loads(checked(LAB/"protocol.json"))["data"]
    require(proto["start"]==START and proto["spec"]==pins["Study.md"] and
            proto["rules"]["sim.py"]==pins["engine/sim.py"],"protocol")
    for group in SYMBOLS:
        for ext in ("json","bin"):
            require(proto["sources"][group][ext]==pins["inputs/"+group+"."+ext],"source digest")
        meta = json.loads(checked(LAB/("inputs/"+group+".json")))
        require(meta["symbols"]==SYMBOLS[group] and meta["group"]==group and
                meta["end"]==meta["start"]+meta["hours"]*HOUR and
                meta["sha"]==pins["inputs/"+group+".bin"],"wrong basket")
        checked(ARCHIVE/"manifest.json" if group=="majors" else SOLANA/"SHA256SUMS",meta["source"])
    return proto


def check_values(values):
    o,h,l,c,q,n,b=values
    require(all(math.isfinite(x) for x in values) and 0<l<=min(o,c)<=max(o,c)<=h
            and q>0 and n>0 and n.is_integer() and 0<=b<=q,"malformed price")


def broad_rows(meta):
    sources = json.loads(checked(ARCHIVE/"manifest.json",meta["source"]))["sources"]
    require(len(sources)==175,"expected monthly files")
    visited=set()
    for entry in sources:
        sym, month = entry["symbol"],entry["month"]
        filename = sym+"-1h-"+month+".zip"
        require(sym in SYMBOLS["majors"] and filename==entry["file"] and
                (sym,month) not in visited,"bad archive entry")
        visited.add((sym,month))
        file = (BTC if sym=="BTCUSDT" else ARCHIVE/"archive")/filename
        data = checked(file,entry["sha256"])
        require(checked(file.with_name(filename+".CHECKSUM")).decode().split()==
                [entry["sha256"],filename],"zip sidecar")
        y,m=map(int,month.split("-"))
        n=24*calendar.monthrange(y,m)[1]
        require(n==entry["bars"]==entry["hours"] and not entry["inactive"],"archive coverage")
        scale = 1000 if y<2025 else 1000000
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            csvname = filename[:-4]+".csv"
            require(z.namelist()==[csvname] and z.getinfo(csvname).file_size < 500000,"archive member")
            rows = list(csv.reader(io.StringIO(z.read(csvname).decode("ascii"))))
        require(len(rows)==n,"monthly rows")
        t=stamp(month)
        for row in rows:
            require(len(row)==12 and int(row[0])==t*scale and int(row[6])==(t+HOUR)*scale-1,"bar alignment")
            vals = tuple(float(row[i]) for i in (1,2,3,4,7,8,10))
            yield sym,t,vals
            t+=HOUR


def linked_rows(meta):
    sums = checked(SOLANA/"SHA256SUMS",meta["source"]).decode("ascii").splitlines()
    check = {name:pin for pin,name in map(str.split,sums)}
    for name in SYMBOLS["solana"]:
        file = name+".csv.gz"
        compressed=checked(SOLANA/file,check[file])
        with gzip.open(io.BytesIO(compressed),"rt",encoding="ascii",newline="") as stream:
            rows=csv.reader(stream)
            require(next(rows)==["t","o","h","l","c","q","n","b"],"bad linked header")
            prev=-1
            for row in rows:
                t=int(row[0])
                require(len(row)==8 and t>prev and not t%HOUR,"linked chronology")
                prev=t
                if meta["start"]<=t<meta["end"]:
                    yield name,t,tuple(map(float,row[1:]))


def market(group):
    meta=json.loads(checked(LAB/("inputs/"+group+".json")))
    prices={sym:{} for sym in meta["symbols"]}
    source=broad_rows if group=="majors" else linked_rows
    binary = checked(LAB/("inputs/"+group+".bin"),meta["sha"])
    require(len(binary)==len(prices)*meta["hours"]*TAPE.size,"price length")
    rebuilt=bytearray(len(binary))
    for s,t,values in source(meta):
        check_values(values)
        require(meta["start"]<=t<meta["end"] and t not in prices[s],"duplicate or external bar")
        j=meta["symbols"].index(s)*meta["hours"]+(t-meta["start"])//HOUR
        TAPE.pack_into(rebuilt,j*TAPE.size,*values)
        prices[s][t]=(values[0],values[2])
    require(bytes(rebuilt)==binary,"reconstructed bytes")
    count=sum(map(len,prices.values()))
    return prices,dict(present_hours=count,missing_hours=len(prices)*meta["hours"]-count,
                       stored_fields=len(binary)//8,reconstructed_sha256=sha(rebuilt),
                       source_manifest_sha256=meta["source"])


def multiplier(bp):
    require(type(bp) is int and 0<=bp<=50,"invalid basis points")
    return P*((10000-bp)/10000)**2


def prefee(r,bp):
    require(type(r) is float and math.isfinite(r) and r>0,"bad price ratio")
    return math.floor(multiplier(bp)*r)-P


def quote(prices, t):
    bar=prices.get(t)
    if bar is not None:
        op,lo=bar
        require(math.isfinite(op) and math.isfinite(lo) and 0<lo<=op,"bad hourly bar")
    return bar


def outcome(prices,d,h):
    a=d+HOUR
    finish=a+h*HOUR
    entry=quote(prices,a)
    if entry is None:
        return "canceled",a,None
    level=entry[0]*.85
    for t in range(a,finish+1,HOUR):
        row=quote(prices,t)
        if row is None:
            return "unresolved",t,None
        if t==finish:
            return "time",t,row[0]/entry[0]
        if row[1]<=level:
            return "stop",t,min(row[0]/entry[0],.85)
    raise AssertionError("missing event")


def passive(prices,left,right):
    start,end=left+HOUR,right-HOUR
    first,last=quote(prices,start),quote(prices,end)
    missing=sum(quote(prices,t) is None for t in range(start,end+HOUR,HOUR))
    if first is None or last is None:
        return None,missing
    return last[0]/first[0],missing


def check_event(event,left,right,last,h,bars):
    d,s,p,reason,when,standard,higher=event
    require(type(d) is int and type(when) is int and left<=d and d>last and
            d%(6*HOUR)==0 and d+(h+1)*HOUR<right,"bad event time")
    require(type(p) is int and p==P and s in bars,"bad ticket or name")
    why,t,r=outcome(bars[s],d,h)
    require((why,t)==(reason,when),"wrong exit")
    if r is None:
        require(standard is None and higher is None,"unknown assigned amount")
    else:
        require(type(standard) is int and type(higher) is int and
                (standard,higher)==(prefee(r,20)-6200,prefee(r,50)-12400),"wrong event proceeds")
    return r


def class_of(n,missing):
    require(type(n) is int and n>=0 and type(missing) is int and missing>=0,"invalid coverage")
    return "UNRESOLVED" if missing else "SHORT" if n<100 else "ELIGIBLE"


def walk(records,proto,key,source,screen,bars):
    group,number,phase=key.split("|")
    arm=int(number)
    h=proto["hours"][arm-1]
    idx=0 if phase=="validation" else 1
    start,end=PERIODS[group][idx:idx+2]
    left,right=stamp(start),stamp(end)
    records=[x for x in records if x["phase"]==phase]
    standard,=[x for x in records if x["scenario"]=="standard"]
    require((standard["start"],standard["end"],standard["id"],standard["group"])==
            (start,end,arm,group) and (standard["fee"],standard["bps"])==(3100,20),"wrong account")
    expected=standard["trades"]
    tally=Counter()
    closed=[]
    cash=START
    block=left-1
    missing=[]
    require(len(source["rows"])==source["scheduled"]==len(screen["events"]),"wrong count")
    for i,(row,attempt) in enumerate(zip(source["rows"],screen["events"],strict=True)):
        d,s,size,reason,at,x,y=row
        r=check_event(row,left,right,block,h,bars)
        state="closed" if r is not None else reason
        require(attempt[:4]==[d,s,size,state],"schedule mismatch")
        require(size+6200<=min(cash//10,820000),"original ticket")
        tally[reason]+=1
        block=at
        if r is None:
            missing.append(dict(position=i,decision=d,hour=at,reason=reason,name=s))
            if reason=="unresolved":
                require(i==len(source["rows"])-1 and standard["unresolved"]==
                        dict(decision=d,asset=s,entry=d+HOUR,unknown=at,size=size),"interrupted path")
            continue
        cash+=x
        require(expected[len(closed)]==[d,s,d+HOUR,at,reason,size,round(r,12),x,cash],"original sale")
        closed.append(Sale(d,s,at,reason,bars[s][d+HOUR][0],bars[s][at][0],r))
    n=len(closed)
    gaps=len(missing)
    initial=missing[0]["position"] if missing else n
    first=missing[0]["decision"] if missing else None
    require(source["closed"]==n==standard["n"]==len(expected)==screen["closed"] and
            source["prefix"]==initial and source["first_gap"]==first,"prefix coverage")
    for kind in ["canceled","unresolved"]:
        require(tally[kind]==source[kind]==screen[kind],"gap mismatch")
    require(tally["canceled"]==standard["audit"].get("no_entry",0) and
            tally["unresolved"]==standard["audit"].get("unpriced",0),"missing-event mismatch")
    require(source["status"]==("UNRESOLVED" if gaps else "COMPLETE") and
            ((source["standard"] is None)==(source["higher"] is None)==bool(gaps)),"completeness")
    needs=class_of(n,gaps)
    counts=dict(status=needs,closed=n,prefix=initial,gaps=missing,stops=tally["stop"],
                scheduled=n+gaps,timed=tally["time"],start=left,end=right)
    if needs!="ELIGIBLE":
        return counts,None
    solsymbol,=[s for s in bars if s.startswith("SOLUS")]
    sol,holes=passive(bars[solsymbol],left,right)
    counts["passive_missing_hours"]=holes
    require(sol is not None and standard["hold_sol"]==prefee(sol,20)-6200,"SOL endpoint")
    require(cash-START==standard["net"]==source["standard"]["all_net"],"standard book")
    stress,=[x for x in records if x["scenario"]=="stress"]
    stress_map={(row[0],row[1],row[3],row[4]):row[5] for row in stress["trades"]}
    stress_sizes=[stress_map.get((row.d,row.symbol,row.at,row.reason)) for row in closed]
    counts["stress_size_comparison"]=dict(archived_sales=len(stress_map),
            same_ticket=stress_sizes.count(P),missing_counterpart=stress_sizes.count(None),
            other_ticket=sum(1 for v in stress_sizes if v not in (P,None)),
            different_sizes=sorted({v for v in stress_sizes if v not in (P,None)}))
    return counts,(closed,sol)


def rebuild():
    proto=authenticate()
    accounts=json.loads(checked(LAB/"teams/skip_ceiling/Bounds.json"))
    screen=json.loads(checked(LAB/"teams/week_reference/Screen.json"))
    keys={f"{g}|{n}|{w}" for g in SYMBOLS for n in range(1,13) for w in ("validation","later")}
    require(set(accounts)==set(screen)==keys,"calendar membership")
    quality,coverage,eligible={},{},{}
    for group in SYMBOLS:
        bars,quality[group]=market(group)
        for n in range(1,13):
            book=json.loads(checked(LAB/("run01/arm-%02d.json"%n)))["books"][group]
            require((book["duration"],book["id"],book["label"])==
                    (proto["hours"][n-1],n,proto["arms"][n-1]),"wrong rule")
            for phase in ("validation","later"):
                key=f"{group}|{n}|{phase}"
                summary,priced=walk(book["outcomes"],proto,key,accounts[key],screen[key],bars)
                coverage[key]=summary
                if priced is not None:
                    eligible[key]=priced
    counts={w:dict(Counter(v["status"] for k,v in coverage.items() if k.endswith(w)))
            for w in ("validation","later")}
    return dict(tapes=quality,calendars=coverage,summary=counts),eligible
