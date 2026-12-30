"""PIP-190, reconstruct prices only for the sealed PIP-187 chronological tickets."""
import csv
from collections import Counter
from datetime import datetime, UTC
from hashlib import sha256
from io import StringIO
import json
from math import floor, isfinite
from pathlib import Path
from struct import Struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
BOUND = LAB/"teams"/"skip_ceiling"
FREEZE = "6c235f328f5954a8e84b5242982308a461bc1ec4d3e209d3e657f4226a935657"
H = 3600
START = 8_000_000
MAX_ORDER = 620_000
RATES = (0,10,20,50)
FEES = (0,310,3100,6200)
PHASES = ("validation","later")
GROUPS = ("majors","solana")


def require(ok, label):
    if not ok:
        raise ValueError(f"PIP-190 {label}")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def json_data(doc):
    return (json.dumps(doc, sort_keys=True, indent=2, allow_nan=False)+"\n").encode("ascii")


def csv_data(rows):
    stream = StringIO(newline="")
    columns = list(rows[0])
    w = csv.DictWriter(stream,fieldnames=columns,lineterminator="\n")
    w.writeheader()
    for r in rows:
        require(list(r)==columns,"column order")
        w.writerow(r)
    return stream.getvalue().encode("ascii")


def emit(name,b):
    path = HERE/name
    require(path==path.resolve() and path.parent==HERE,"output scope")
    if not path.exists():
        with path.open("xb") as f:
            f.write(b)
    require(path.read_bytes()==b,"changed output "+name)
    return digest(path)


def verify_inputs():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated
            and sys.flags.no_site and not sys.flags.optimize,"use Python 3.12 -B -I -S")
    require(digest(HERE/"Freeze.json")==FREEZE,"frozen design")
    frozen = read(HERE/"Freeze.json")
    for field,folder in (("design",HERE),("lab",LAB)):
        for item,expected in frozen[field].items():
            path = folder/item
            require(path.resolve()==path and path.is_relative_to(folder) and digest(path)==expected,item)
    seal = read(BOUND/"Seal.json")["method"]
    require(all(frozen["lab"][f]==d for f,d in seal["bindings"].items()),"prior inputs")
    bound = read(BOUND/"Receipt.json")
    agreed = read(BOUND/"review"/"Agreement.json")["bound"]
    require(agreed["lead"]==agreed["independent"]==digest(BOUND/"Bounds.json")==bound["results"]
            and bound["seal"]==digest(BOUND/"Seal.json"),"prior agreement")
    protocol = read(LAB/"protocol.json")["data"]
    original = read(LAB/"run01"/"receipt.json")
    require(original["plan"]==digest(LAB/"protocol.json") and original["digest"]==digest(LAB/"run01"/"outcomes.json"),
            "original chain")
    require(protocol["start"]==START and protocol["scenarios"]==
            [["standard",20,3100],["stress",50,6200],["lower",10,310]],"original model")
    return protocol


def timestamp(month):
    return int(datetime.fromisoformat(month+"-01").replace(tzinfo=UTC).timestamp())


def pre_fixed(p,ratio,bp):
    require(type(p) is int and p>0 and type(bp) is int and 0<=bp<=50 and isfinite(ratio) and ratio>=0,"price")
    # Match Round 1's order of operations. No stored rounded ratio is used here.
    return floor(p*((10000-bp)/10000)**2*ratio)-p


def from_tape(group):
    meta = read(LAB/"inputs"/(group+".json"))
    source = LAB/"inputs"/(group+".bin")
    packet = Struct("<7d")
    raw = source.read_bytes()
    n = meta["hours"]
    require(meta["group"]==group and meta["end"]-meta["start"]==n*H and meta["sha"]==sha256(raw).hexdigest(),"market metadata")
    require(len(raw)==n*len(meta["symbols"])*packet.size and len(set(meta["symbols"]))==7,"tape shape")
    quotes = {}
    for j,s in enumerate(meta["symbols"]):
        bars = {}
        for k in range(n):
            row = packet.unpack_from(raw,(j*n+k)*packet.size)
            if not any(row):
                continue
            op,hi,lo,close,*_ = row
            require(all(map(isfinite,row)) and 0<lo<=min(op,close)<=max(op,close)<=hi,"invalid candle")
            bars[meta["start"]+H*k]=(op,lo)
        quotes[s]=bars
    return quotes


def outcome(bars,t,hours):
    buy=t+H
    if buy not in bars:
        return "canceled",buy,None
    entry=bars[buy][0]
    due=buy+hours*H
    for clock in range(buy,due,H):
        if clock not in bars:
            return "unresolved",clock,None
        op,low=bars[clock]
        if low<=.85*entry:
            return "stop",clock,min(.85,op/entry)
    if due not in bars:
        return "unresolved",due,None
    return "time",due,bars[due][0]/entry


def sol_hold(bars,left,right):
    buy,exit_=left+H,right-H
    gaps=sum(t not in bars for t in range(buy+H,exit_,H))
    eligible=buy in bars and exit_ in bars
    ratio=bars[exit_][0]/bars[buy][0] if eligible else None
    return ratio,dict(entry=buy,sale=exit_,intervening_gaps=gaps,
                      entry_hex=bars[buy][0].hex() if buy in bars else None,
                      sale_hex=bars[exit_][0].hex() if exit_ in bars else None,
                      ratio_hex=ratio.hex() if eligible else None)


def classify(canceled,unpriced,closed):
    if canceled or unpriced:
        return "UNRESOLVED"
    return "ELIGIBLE" if closed>=100 else "SHORT"


def check_calendar(tape,key,account,schedule,prior,duration,period,label):
    basket,ident,phase=key.split("|")
    left,right=map(timestamp,period)
    require(account["start"]==period[0] and account["end"]==period[1] and account["phase"]==phase
            and account["group"]==basket and account["id"]==int(ident) and account["scenario"]=="standard","range")
    sol="SOLUSDT" if basket=="majors" else "SOLUSDC"
    hold,reference=sol_hold(tape[sol],left,right)
    normal_sol=pre_fixed(MAX_ORDER,hold,20)-6200 if hold is not None else None
    require(account["hold_sol"]==normal_sol,"original SOL")
    locked=iter(account["trades"])
    prior_end=left-H
    cash=START
    gaps=[]
    sold=[]
    counts=Counter()
    for i,(row,screen) in enumerate(zip(prior["rows"],schedule["events"],strict=True)):
        t,s,p,reason,when,normal,high=row
        require([t,s,p]==screen[:3] and left<=t and t%(6*H)==0 and prior_end<t and t+(1+duration)*H<right,
                "clock or ticket")
        expected_size=min(MAX_ORDER,(min(820000,cash//10)-6200)//10000*10000)
        require(p==expected_size and 420000<=p<=620000 and p%10000==0,"original size")
        bars=tape[s]
        actual,clock,r=outcome(bars,t,duration)
        require((reason,when)==(actual,clock),"sale clock")
        counts[reason]+=1
        prior_end=clock
        if r is None:
            require(screen[3]==reason and normal is None and high is None,"absent price not carried")
            if reason=="unresolved":
                require(i+1==len(prior["rows"]) and account["unresolved"]==
                        dict(decision=t,asset=s,entry=t+H,unknown=clock,size=p),"unresolved terminal")
            gaps.append(dict(decision=t,missing_price_utc=when,reason=reason,symbol=s,prefix=i))
            continue
        require(screen[3]=="closed" and normal==pre_fixed(p,r,20)-6200 and high==pre_fixed(p,r,50)-12400,
                "PIP-187 pricing")
        cash+=normal
        old=next(locked)
        require(old==[t,s,t+H,when,reason,p,round(r,12),normal,cash],"original ledger")
        sold.append(dict(key=key,decision=t,symbol=s,entry=t+H,sale=when,reason=reason,principal=p,
                         entry_hex=bars[t+H][0].hex(),sale_open_hex=bars[when][0].hex(),sale_low_hex=bars[when][1].hex(),
                         ratio_hex=r.hex(),worse_open=int(reason=="stop" and r<.85)))
    require(next(locked,None) is None and cash-START==account["closed_net"],"previous settlements")
    qty=len(sold)
    state=classify(counts["canceled"],counts["unresolved"],qty)
    prefix=gaps[0]["prefix"] if gaps else qty
    require(qty==prior["closed"]==schedule["closed"]==account["n"] and prefix==prior["prefix"],"calendar count")
    require((gaps[0]["decision"] if gaps else None)==prior["first_gap"],"first failure")
    require(prior["scheduled"]==schedule["scheduled"]==qty+len(gaps) and prior["canceled"]==schedule["canceled"]==counts["canceled"]
            and prior["unresolved"]==schedule["unresolved"]==counts["unresolved"],"event totals")
    require((state=="UNRESOLVED")==bool(gaps)==(prior["status"]=="UNRESOLVED"),"coverage")
    for why,field in (("stop","stop"),("time","time"),("canceled","no_entry"),("unresolved","unpriced")):
        require(counts[why]==account["audit"].get(field,0),"original reason")
    if not gaps:
        require(account["net"]==prior["standard"]["all_net"]==cash-START,"published standard")
    else:
        require(prior["standard"] is None and prior["higher"] is None,"incomplete suppression")
    coverage=dict(group=basket,id=int(ident),rule=label,phase=phase,period=period,start=left,end_exclusive=right,
                  status=state,source_status=prior["status"],closed=qty,prefix=prefix,gaps=gaps,
                  canceled=counts["canceled"],unresolved=counts["unresolved"],scheduled=prior["scheduled"],
                  timed=counts["time"],stops=counts["stop"],worse_opens=sum(x["worse_open"] for x in sold),
                  reviews=account["audit"]["reviews"],sol=reference)
    return coverage,sold,hold


def archived(protocol):
    full=read(BOUND/"Bounds.json")
    weekly=read(LAB/"teams"/"week_reference"/"Screen.json")
    arms=read(LAB/"run01"/"outcomes.json")
    summaries={f'{r["group"]}|{r["id"]}|{r["phase"]}':r for r in arms
               if r["scenario"]=="standard" and r["phase"] in PHASES}
    require(set(full)==set(weekly)==set(summaries) and len(full)==48,"source universe")
    original={}
    for arm in range(1,13):
        record=read(LAB/"run01"/f"arm-{arm:02d}.json")
        require(record["arm"]==arm and record["plan"]==digest(LAB/"protocol.json"),"binding")
        for group in GROUPS:
            book=record["books"][group]
            require(book["duration"]==protocol["hours"][arm-1] and book["label"]==protocol["arms"][arm-1],"name/time")
            for a in book["outcomes"]:
                if a["scenario"]=="standard" and a["phase"] in PHASES:
                    key=f'{group}|{arm}|{a["phase"]}'
                    require({x:y for x,y in a.items() if x!="trades"}==summaries[key],"original summary")
                    original[key]=a
    require(set(full)==set(original),"calendar keys")
    inventory,books={},{}
    for group in GROUPS:
        tape=from_tape(group)
        dates=protocol["periods"][group]
        for number,phase in enumerate(PHASES,1):
            period=dates[number:number+2]
            for arm in range(1,13):
                key=f"{group}|{arm}|{phase}"
                coverage,events,control=check_calendar(tape,key,original[key],weekly[key],full[key],
                                        protocol["hours"][arm-1],period,protocol["arms"][arm-1])
                inventory[key]=coverage
                if coverage["status"]=="ELIGIBLE":
                    require(control is not None,"missing SOL endpoint")
                    for row in events:
                        v=float.fromhex(row["ratio_hex"])
                        for b in RATES:
                            row[f"base_{b}"]=pre_fixed(row["principal"],v,b)
                    books[key]=(events,control)
        del tape
    require(len(books)==10 and sum(r["closed"] for r in inventory.values())==3309,"scope")
    return inventory,books
