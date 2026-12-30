"""PIP-197. Only already-published public prices and calendars are read."""
import csv
from datetime import datetime, UTC
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path
from struct import Struct
import sys

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[1]
OLD=ROOT.parent/"price_room"
MONTHS=ROOT.parent/"adaptive_stability"
PIN="d96e621de2dc7bb612d8498fcd47e265ba8541eb947730fa28701370ca976aa0"
HOUR=3600
Q=1_000_000
WINDOWS={"validation":("2025-08","2026-02"),"later":("2026-02","2026-08")}
CASES={"small":(8*Q,620000,820000),"idle":(40000*Q,620000,820000),"scaled":(40000*Q,3100*Q,4100*Q)}
RATES={"free":(0,0),"lower":(1000,310),"standard":(2000,3100),"higher":(5000,6200)}


def check(ok,name):
    if not ok:
        raise ValueError("PIP-197 "+name)


def stamp(s):
    return int(datetime.fromisoformat(s+"-01T00:00:00+00:00").timestamp())


def month(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m")


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def csv_read(path):
    with path.open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def csv_body(rows):
    buffer=StringIO(newline="")
    labels=list(rows[0])
    w=csv.DictWriter(buffer,fieldnames=labels,lineterminator="\n")
    w.writeheader()
    for r in rows:
        check(list(r)==labels,"uniform headings")
        w.writerow(r)
    return buffer.getvalue().encode()


def packed(doc):
    return (json.dumps(doc,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")


def record(name,data):
    path=ROOT/name
    check(path.resolve()==path and path.parent==ROOT,"output")
    raw=data if isinstance(data,bytes) else packed(data)
    if not path.exists():
        with path.open("xb") as f:
            f.write(raw)
    check(path.read_bytes()==raw,"different saved "+name)
    return sha(path)


def inputs():
    check(sys.version_info[:2]==(3,12) and not sys.flags.optimize and sys.flags.no_site and
          sys.flags.isolated and sys.dont_write_bytecode,"Python 3.12 -B -I -S")
    check(sha(ROOT/"Freeze.json")==PIN,"frozen study")
    design=load(ROOT/"Freeze.json")
    for d,key in ((ROOT,"design"),(LAB,"lab")):
        for name,want in design[key].items():
            check((d/name).resolve()==d/name and sha(d/name)==want,"input digest "+name)
    check(load(OLD/"Agreement.json")["mismatches"]==0,"prior comparison")
    for n in ("Grid.csv","Sales.csv","Coverage.json"):
        check(sha(OLD/n)==load(OLD/"Receipt.json")["sha256"][n]==load(OLD/"Handoff.json")["sha256"][n],"prior receipt")
    for n in ("Monthly.csv","Results.json","Matched.csv"):
        check(sha(MONTHS/n)==load(MONTHS/"Agreement.json")["pins"][n],"prior monthly receipt")
    manifest=load(LAB/"protocol.json")["data"]
    check(manifest["hours"][10]==24 and manifest["arms"][10]=="Adaptive mix" and
          manifest["start"]==8*Q and manifest["sources"]["majors"]["bin"]==sha(LAB/"inputs"/"majors.bin"),"input model")
    receipt=load(LAB/"run01"/"receipt.json")
    check(receipt["plan"]==sha(LAB/"protocol.json") and receipt["records"][10]["sha"]==sha(LAB/"run01"/"arm-11.json"),
          "arm receipt")
    check(load(ROOT.parent/"skip_ceiling"/"Receipt.json")["results"]==sha(ROOT.parent/"skip_ceiling"/"Bounds.json"),
          "calendar receipt")


def pre_fixed(p,q,ratio):
    check(type(p) is int and p>0 and type(q) is int and 0<=q<=Q and math.isfinite(ratio) and ratio>0,
          "price or charge")
    return math.floor(p*((Q-q)/Q)**2*ratio)-p


def bars():
    data=load(LAB/"inputs"/"majors.json")
    raw=(LAB/"inputs"/"majors.bin").read_bytes()
    fmt=Struct("<7d")
    length=data["hours"]
    check(data["start"]+length*HOUR==data["end"] and data["sha"]==sha256(raw).hexdigest()
            and len(raw)==fmt.size*length*7 and len(data["symbols"])==7,"shape")
    right={}
    for j,s in enumerate(data["symbols"]):
        tape={}
        for i in range(length):
            moment=data["start"]+i*HOUR
            row=fmt.unpack_from(raw,fmt.size*(i+j*length))
            if not any(row):
                continue
            op,hi,low,close,*_=row
            check(all(map(math.isfinite,row)) and 0<low<=min(op,close)<=max(op,close)<=hi,"bad bar")
            tape[moment]=(op,low)
        right[s]=tape
    return right


def ratio_for(series,decision,period=24):
    entry=decision+HOUR
    if entry not in series:
        return None
    price=series[entry][0]
    sale=entry+period*HOUR
    for t in range(entry,sale,HOUR):
        if t not in series:
            return None
        op,low=series[t]
        if low<=.85*price:
            return "stop",t,min(.85,op/price)
    if sale not in series:
        return None
    return "time",sale,series[sale][0]/price


def originals():
    tape=bars()
    original=load(LAB/"run01"/"arm-11.json")["books"]["majors"]
    check(original["id"]==11 and original["duration"]==24,"arm")
    history=csv_read(OLD/"Sales.csv")
    screen=load(ROOT.parent/"skip_ceiling"/"Bounds.json")
    monthly=csv_read(MONTHS/"Matched.csv")
    rows=[]
    refs={}
    for w,months in WINDOWS.items():
        key="majors|11|"+w
        begin,end=map(stamp,months)
        published=[r for r in history if r["key"]==key]
        by_month=[r for r in monthly if r["key"]==key]
        a,=[v for v in original["outcomes"] if v["phase"]==w and v["scenario"]=="standard"]
        bound=screen[key]
        check(bound["status"]=="COMPLETE" and bound["closed"]==len(published)==a["n"]==124,"size")
        previous=begin-HOUR
        for row,b,m,leg in zip(published,bound["rows"],by_month,a["trades"],strict=True):
            d,s,p,why,t,standard,higher=b
            check(begin<=d and d%21600==0 and d>previous and d+25*HOUR<end and p==620000,"schedule")
            data=tape[s]
            observed=ratio_for(data,d)
            check(observed is not None,"unknown price")
            reason,at,ratio=observed
            check((reason,at)==(why,t),"original exit")
            check(leg[:7]==[d,s,d+HOUR,t,reason,p,round(ratio,12)] and leg[7]==standard,"raw ledger")
            check([int(row[k]) for k in ("decision","entry","sale","principal")]==[d,d+HOUR,t,p] and
                  row["reason"]==why and row["symbol"]==s and row["ratio_hex"]==ratio.hex()
                  and row["entry_hex"]==data[d+HOUR][0].hex() and row["sale_open_hex"]==data[t][0].hex()
                  and row["sale_low_hex"]==data[t][1].hex(),"PIP-190 ratio")
            check(all(row[k]==m[k] for k in m.keys() & row.keys()),"PIP-191 event data")
            for q,f in RATES.values():
                check(int(row[f"base_{q//100}"])==pre_fixed(p,q,ratio),"base charges")
            check(standard==pre_fixed(p,2000,ratio)-6200 and higher==pre_fixed(p,5000,ratio)-12400,"PIP-187")
            rows.append(dict(window=w,decision=d,symbol=s,entry=d+HOUR,sale=t,reason=why,ratio_hex=ratio.hex()))
            previous=t
        sol=tape["SOLUSDT"]
        check(all(t in sol for t in range(begin+HOUR,end,HOUR)),"SOL coverage")
        ratio=sol[end-HOUR][0]/sol[begin+HOUR][0]
        check(ratio.hex()==load(OLD/"Coverage.json")[key]["sol"]["ratio_hex"] and
              pre_fixed(620000,2000,ratio)-6200==a["hold_sol"],"SOL ratio")
        refs[w]=dict(entry=begin+HOUR,sale=end-HOUR,ratio_hex=ratio.hex(),
                     entry_hex=sol[begin+HOUR][0].hex(),exit_hex=sol[end-HOUR][0].hex(),
                     reviews=a["audit"]["reviews"],triggers=a["audit"]["signals"],
                     stops=sum(o["reason"]=="stop" for o in rows if o["window"]==w),
                     missing=0,months=sorted({month(t) for t in range(begin,end,24*HOUR)}))
        check(len(refs[w]["months"])==6,"six months")
    return rows,refs
