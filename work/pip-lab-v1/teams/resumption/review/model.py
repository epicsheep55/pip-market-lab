"""PIP-54 independent event-driven reconstruction from the PIP-47 pinned archives."""
from collections import Counter
import csv
import datetime as dt
from hashlib import sha256
import json
from math import floor
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
TEST=HERE.parent
PRIOR=TEST.parent/"extension_history"
READER=PRIOR/"review"
RECEIPT="185ec6266b995da4db04cdbf397831c7c925772f03ae6421a9c203fffead6355"
FROZEN="6c30ae1b4689cdd3c4a7abb742851912d3bef86afdfad63426fbbc941a19bddc"
PLAN="0f148b78074c538a0e35f42b42b7c66be79afd8e5104ee1e6c658f63b22fbdc8"
START=8_000_000
MODES=("base","severe","loss","timer")
COSTS={"standard":(20,3100,1.),"stress":(50,6200,1.),"lower":(10,310,1.),"sale15":(20,3100,.9985)}


def need(condition,*why):
    if not condition:
        raise AssertionError(why)


def digest(path):
    h=sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(262144),b""):
            h.update(chunk)
    return h.hexdigest()


def packed(data):
    return (json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def persist(name, data):
    f=HERE/name
    need(f.resolve().parent==HERE)
    if not f.exists():
        with f.open("xb") as stream:
            stream.write(data)
    need(f.read_bytes()==data,"preserve original audit",name)


need(digest(READER/"Frozen.json")==FROZEN)
reader_lock=json.loads((READER/"Frozen.json").read_bytes())["sealed"]
need(digest(READER/"reproduce.py")==reader_lock["program"])
sys.path.insert(0,str(READER))
import reproduce as parsing


def validate_sources():
    need(digest(TEST/"Plan.json")==PLAN)
    protocol=json.loads((TEST/"Plan.json").read_bytes())["sealed"]
    need(digest(TEST/"Protocol.md")==protocol["protocol"])
    need(digest(TEST/"lock.py")==protocol["lock"])
    for path,required in protocol["pip47"].items():
        need(digest(PRIOR/path)==required)
    need(parsing.lock()==reader_lock,"archived inputs")
    need(digest(PRIOR/"results"/"Receipt.json")==RECEIPT)
    proof=json.loads((PRIOR/"results"/"Receipt.json").read_bytes())["sealed"]
    for field in ("cases","trades","passive","windows","renewals"):
        need(digest(PRIOR/"results"/(field+".csv"))==proof["files"][field]["sha256"])


class Market(parsing.Market):
    """Use the certified raw reader only. Rebuild signal timing and ranks separately."""
    def prepare(self):
        self.ranks={t:{} for t in range(self.index(self.edges[1]),self.n,6)}
        for name in self.symbols:
            prices=self.close[name]
            sequence=0
            for i,last in enumerate(prices):
                sequence=sequence+1 if last>0 else 0
                if sequence>=168 and i+1 in self.ranks:
                    w=last/prices[i-167]-1
                    d=last/prices[i-72]-1
                    self.ranks[i+1][name]=w+.5*d if min(w,d)>0 else None


def choices(m,omitted):
    result={}
    for t,raw in m.ranks.items():
        candidates=[(-score,s) for s,score in raw.items() if score is not None and s!=omitted]
        n=len(raw)-(omitted in raw)
        result[t]=(n,min(candidates)[1] if n>=4 and candidates else None)
    return result


def iso(t):
    if t is None:
        return None
    return dt.datetime.fromtimestamp(t,dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def ticket(cash,fee):
    return next((p for p in range(620000,419999,-10000)
                 if p+2*fee<=820000 and 10*(p+2*fee)<=cash),0)


def account(stake,ratio,case,severe=False):
    bps,fee,haircut=COSTS[case]
    paid=stake+fee
    if ratio is None:
        return dict(paid=paid,received=0,raw=-stake,friction=fee,net=-paid)
    factor=((10000-bps)/10000)**2
    received=floor(stake*factor*ratio*haircut*(.90 if severe else 1.))-fee
    raw=floor(stake*ratio)-stake
    return dict(paid=paid,received=received,raw=raw,friction=raw-(received-paid),net=received-paid)


def wait_for_reopening(op,missing,end,mode):
    """Only opening-price presence is read. Never inspect a low, target or candidate here."""
    need(op[missing]==0)
    width=8 if mode=="severe" else 3
    streak=0
    gap_count=1
    resets=0
    first=None
    for t in range(missing+1,end):
        if not op[t]:
            gap_count+=1
            resets+=int(streak>0)
            streak=0
            continue
        if first is None:
            first=t
        streak+=1
        if streak==width:
            return dict(first=first,confirmed=t-width+1,eligible=t,absent=gap_count,restarts=resets)
    return dict(first=first,confirmed=end-streak if streak else None,eligible=None,
                absent=gap_count,restarts=resets)


def position(m,signals,name,entry,limit,extend,mode,principal,balance):
    op=m.open[name]
    low=m.low[name]
    basis=op[entry]
    due=entry+96
    need(basis>0 and due<limit)
    votes=[]
    gaps=[]
    pending=None
    continuations=0
    t=entry
    while t<limit:
        if extend and t==due-1:
            number,best=signals[t]
            pending=dict(hour=t,due=due,available=number,leader=best,
                         approved=number>=4 and best==name and due+96<limit,
                         effective=False,balance=balance,stake=principal,disposition=None)
            votes.append(pending)
        if not op[t]:
            if pending:
                pending["disposition"]="gap_due" if t==due else "gap_decision"
            pending=None
            extend=False
            recovery=wait_for_reopening(op,t,limit,mode)
            gaps.append(dict(missing=t,due=due,entry=entry,symbol=name,extensions=continuations,
                             stake=principal,cash=balance,**recovery))
            t=recovery["eligible"]
            if t is None:
                return None,None,None,gaps,votes,continuations
            if mode=="loss":
                return t,"writeoff",None,gaps,votes,continuations
            if mode!="timer":
                return t,"forced",op[t]/basis,gaps,votes,continuations
        if t>=due:
            if pending and pending["approved"]:
                need(t==due and not gaps)
                pending["effective"]=True
                pending["disposition"]="carry"
                pending=None
                continuations+=1
                due+=96
            else:
                if pending:
                    pending["disposition"]="sold"
                return t,"time",op[t]/basis,gaps,votes,continuations
        if low[t]<=.85*basis:
            if pending:
                pending["disposition"]="stop_before"
            if votes and votes[-1]["effective"] and votes[-1]["due"]==t:
                votes[-1]["disposition"]="stop_at_due"
            return t,"stop",min(.85,op[t]/basis),gaps,votes,continuations
        t+=1
    raise ValueError("held through boundary without gap")


def play(m,signals,start,end,rule,case,mode,omit=""):
    fee=COSTS[case][1]
    size=len(m.symbols)-bool(omit)
    cash=high=START
    events,interruptions,renewals=[],[],[]
    counts=Counter()
    last_close=rightmost=-1
    frozen_slots=set()
    unknown=None
    for t in range(start,end,6):
        if t in frozen_slots:
            counts["suspended"]+=1
            continue
        number,symbol=signals[t]
        counts["reviews"]+=1
        counts["missing_histories"]+=size-number
        if number<4:
            counts["no_quorum"]+=1
        elif not symbol:
            counts["no_pick"]+=1
        elif t<=last_close:
            counts["busy"]+=1
        elif t+97>=end:
            counts["too_late"]+=1
        elif not (principal:=ticket(cash,fee)):
            counts["too_small"]+=1
        elif not m.open[symbol][t+1]:
            counts["missed_entry"]+=1
        else:
            entry=t+1
            cash-=principal+fee
            counts["entries"]+=1
            out,why,ratio,gaps,votes,n=position(m,signals,symbol,entry,end,rule=="renew",mode,principal,cash)
            for v in votes:
                v.update(entry=entry,symbol=symbol)
            for g in gaps:
                right=end if g["eligible"] is None else g["eligible"]+1
                frozen_slots.update(range((1+g["missing"]//6)*6,right,6))
            renewals.extend(votes)
            interruptions.extend(gaps)
            if out is None:
                unknown=dict(entry=entry,symbol=symbol,stake=principal,extensions=n,missing=gaps[-1]["missing"])
                last_close=end
                continue
            last_close=out
            flows=account(principal,ratio,case,mode=="severe" and why=="forced")
            cash+=flows["received"]
            high=max(high,cash)
            counts["draw"]=max(counts["draw"],high-cash)
            counts["duration"]+=out-entry
            counts["stake_hours"]+=(out-entry)*principal
            counts["max_duration"]=max(counts["max_duration"],out-entry)
            counts[why]+=1
            counts["extended"]+=int(n>0)
            counts["postgap"]+=int(bool(gaps) and why in ("stop","time"))
            counts["ordinary"]+=int(not gaps)
            if why!="writeoff":
                counts["sales"]+=1
                counts["wins"]+=int(flows["net"]>0)
                counts["sale_net"]+=flows["net"]
                if t-168>rightmost:
                    counts["disjoint"]+=1
                    rightmost=out
            why="post_"+why if gaps and why in ("stop","time") else why
            events.append(dict(decision=t,entry=entry,symbol=symbol,exit=out,reason=why,
                               stake=principal,cash=cash,ratio=ratio,extensions=n,
                               first_gap=gaps[0]["missing"] if gaps else None,gaps=len(gaps),**flows))
    net=sum(e["net"] for e in events)
    need(cash==START+net-(unknown["stake"]+fee if unknown else 0))
    need(not any(r["disposition"] is None for r in renewals))
    need(counts["reviews"]+counts["suspended"]==len(range(start,end,6)))
    need(counts["sales"]==counts["forced"]+counts["ordinary"]+counts["postgap"])
    return dict(events=events,gaps=interruptions,renewals=renewals,counts=counts,cash=cash,
                unknown=unknown,closed_net=net,net=net if not unknown else None)


def details(m,r,end):
    c=r["counts"]
    e=r["events"]
    sales=[x for x in e if x["reason"]!="writeoff"]
    missing=r["unknown"]
    c["open_hours"]=end-missing["entry"] if missing else 0
    c["extensions"]=sum(int(v["effective"]) for v in r["renewals"])
    c["approvals"]=sum(int(v["approved"]) for v in r["renewals"])
    c["wait_hours"]=sum((g["eligible"] or end)-g["missing"] for g in r["gaps"])
    c["missing"]=sum(g["absent"] for g in r["gaps"])
    c["restarts"]=sum(g["restarts"] for g in r["gaps"])
    c["gap_count"]=len(r["gaps"])
    c["writeoff_net"]=sum(x["net"] for x in e if x["reason"]=="writeoff")
    c["forced_net"]=sum(x["net"] for x in e if x["reason"]=="forced")
    for field in ("received","paid","friction","raw"):
        c[field]=sum(x[field] for x in e)
    need(c["sale_net"]+c["writeoff_net"]==r["closed_net"]==c["raw"]-c["friction"])
    need(c["extensions"]==sum(x["extensions"] for x in e)+(missing or {}).get("extensions",0))
    r["close_100"]=m.ts(sales[99]["exit"]) if len(sales)>=100 else None
    levels={"asset":Counter(),"month":Counter(),"sale":Counter()}
    for event in e:
        when=m.ts(event["exit"])
        levels["asset"][event["symbol"]]+=event["net"]
        levels["month"][iso(when)[:7]]+=event["net"]
        if event["reason"]!="writeoff":
            levels["sale"][str(when)]=event["net"]
    r["concentration"]={}
    for field,contributors in levels.items():
        high=max([0]+list(contributors.values()))
        who=max([name for name,v in contributors.items() if v==high and high>0],default="")
        positive=sum(v for v in contributors.values() if v>0)
        r["concentration"][field]=dict(name=who,amount=high,positive=positive,
                                         without=None if missing else r["net"]-high)


def prior_rows(name):
    with (PRIOR/"results"/(name+".csv")).open(encoding="utf8",newline="") as stream:
        yield from csv.DictReader(stream)


def scenarios():
    validate_sources()
    dates=list(prior_rows("windows"))
    need(len(dates)==82)
    for key,name in (("A","earlier"),("B","legacy")):
        m=Market(key)
        for omit in [""]+m.symbols:
            signals=choices(m,omit)
            for row in dates:
                full=row["window"]=="full"
                if row["group"]!=name or (omit and not full):
                    continue
                start,end=m.index(row["start"]),m.index(row["end"])
                for case in (tuple(COSTS) if full else ("standard",)):
                    for rule in (("renew",) if omit else ("fixed","renew")):
                        for mode in MODES:
                            result=play(m,signals,start,end,rule,case,mode,omit)
                            details(m,result,end)
                            tag="|".join((mode,name,row["window"],rule,case,omit))
                            yield tag,m,start,end,result
        del m


def compact(m,r):
    item=dict(epoch=m.anchor)
    for field,value in r.items():
        if field in ("events","gaps","renewals"):
            item[field+"_digest"]=sha256(packed(value)).hexdigest()
            item[field+"_count"]=len(value)
        else:
            item[field]=value
    return item
