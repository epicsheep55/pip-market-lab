"""PIP-47 independent event replay. No external modules, services or other simulation code."""
import array
import collections
import csv
import datetime as dt
from decimal import Decimal as D
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import sys
import zipfile

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
BASE=LAB/"teams"/"legacy"/"results"
TICKERS={"A":"ADA BCH BTC ETH LTC XEM XRP","B":"BCH BNB BTC EOS ETH LTC XRP"}
COSTS={"standard":(20,3100,1.),"stress":(50,6200,1.),"lower":(10,310,1.),"sale15":(20,3100,.9985)}
REQUIRED={
    "teams/extension_history/Protocol.md":"f69b46e105651abf4aa499e2569072bc46a1fc636595450816b3a32ecbe6379a",
    "fresh2/hours.bin":"d05a230c49ebc7eb9e7b76a7b8bca84a11d17dc0fa59e17a693436fe9921f032",
    "fresh2/Protocol.json":"e9ddcbc69cd0a8af02986b067e57aa9521b57e959bd7cfb06538ed44522073ff",
    "teams/legacy/results/sources.csv":"da990e2753dd5daf5279c003247581b4b389b0ecf8e6b9d78a11ed9d8dde3ae0",
    "teams/legacy/results/coverage.csv":"6965d34ef2a5f94f77989d88dcf67d0133db830ffafe696019ecd12d4f085f3e",
    "teams/legacy/results/outages.csv":"5f7e76d76f3d8fe17dbc9abd99dc308fc14e29d148eff15c50048557c7362fc6",
    "teams/hold_extension/Protocol.md":"8594bcdec1a1d81c14a986eee84cb7df714287f902225e67ff0012a35efdb3d3"}
START=8_000_000
DOLLAR=1_000_000
G=3600


def certify(ok,*msg):
    if not ok:raise ValueError(msg)


def sha(path):
    certify(path.is_file() and path.resolve()==path and not path.is_symlink(),"input",path.name)
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


def lock():
    for ref,want in REQUIRED.items():certify(sha(LAB/ref)==want,"input changed",ref)
    return {"sources":REQUIRED,"design":sha(HERE/"Plan.md"),"program":sha(Path(__file__).resolve())}


def persist(path,value):
    raw=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode("ascii")
    if path.exists():certify(path.read_bytes()==raw,"existing output changed",path.name)
    else:
        with path.open("xb") as fp:fp.write(raw)


def now():
    return dt.datetime.now(dt.UTC).isoformat()


def epoch(m):
    return int(dt.datetime.fromisoformat(m+"-01").replace(tzinfo=dt.UTC).timestamp())


def ym(t):
    return dt.datetime.fromtimestamp(t,dt.UTC).strftime("%Y-%m")


def csvrows(name):
    with (BASE/name).open(encoding="ascii",newline="") as stream:
        yield from csv.DictReader(stream)


class Market:
    def __init__(self,key):
        self.key=key
        self.symbols=[v+"USDT" for v in TICKERS[key].split()]
        start=2018 if key=="A" else 2020
        months=24 if key=="A" else 49
        self.edges=[f"{start+i//12}-{1+i%12:02}" for i in range(months+1)]
        self.anchor=epoch(self.edges[0])
        self.n=self.index(self.edges[-1])
        self.open={s:array.array("d",[0])*self.n for s in self.symbols}
        self.low={s:array.array("d",[0])*self.n for s in self.symbols}
        self.close={s:array.array("d",[0])*self.n for s in self.symbols}
        self.strict=set()
        if key=="A":self.load_A()
        else:self.load_B()
        self.choices={}
        self.prepare()

    def index(self,m):
        return (epoch(m)-self.anchor)//G

    def ts(self,i):
        return self.anchor+G*i

    def load_A(self):
        cfg=json.loads((LAB/"fresh2"/"Protocol.json").read_bytes())
        certify(self.symbols==cfg["design"]["roster"] and self.edges[:-1]==cfg["design"]["dates"],"A layout")
        row=struct.Struct("<7d")
        with (LAB/"fresh2"/"hours.bin").open("rb") as f:
            for s in self.symbols:
                for i in range(self.n):
                    v=row.unpack(f.read(row.size))
                    if any(v):
                        o,h,l,c,q,n,b=v
                        certify(0<l<=min(o,c)<=max(o,c)<=h and n>0 and q>0 and 0<=b<=q,"A invalid",s,i)
                        self.open[s][i],self.low[s][i],self.close[s][i]=o,l,c
            certify(not f.read(1),"A tail")

    def load_B(self):
        seen=set()
        drops={}
        for src in csvrows("sources.csv"):
            zipfile_path=LAB.parent/src["path"]
            sym,month=zipfile_path.stem.split("-1h-")
            certify(month in self.edges[:-1] and sym in self.symbols and (sym,month) not in seen,"B identity")
            seen.add((sym,month))
            check_path=zipfile_path.with_name(zipfile_path.name+".CHECKSUM")
            certify(sha(zipfile_path)==src["archive_sha256"] and sha(check_path)==src["checksum_sha256"],"B hash")
            certify(check_path.read_text("ascii").split()==[src["archive_sha256"],zipfile_path.name],"B checksum")
            left=self.index(month)
            right=self.index(self.edges[self.edges.index(month)+1])
            valid=0
            prev=left-1
            with zipfile.ZipFile(zipfile_path) as z:
                certify(z.namelist()==[zipfile_path.stem+".csv"],"B member")
                with z.open(z.namelist()[0]) as content:
                    for v in csv.reader(io.TextIOWrapper(content,encoding="ascii",newline="")):
                        certify(len(v)==12,"B shape")
                        mill=int(v[0])
                        i,delta=divmod(mill-self.anchor*1000,3_600_000)
                        certify(not delta and prev<i<right,"B order")
                        for p in range(prev+1,i):drops[sym,self.ts(p)]="absent"
                        prev=i
                        if int(v[6])!=mill+3599999:
                            drops[sym,self.ts(i)]="invalid_close_time"
                            continue
                        o,h,l,c,units,q,base,buy=map(float,[v[k] for k in (1,2,3,4,5,7,9,10)])
                        if not int(v[8]) or not q or not units:
                            drops[sym,self.ts(i)]="inactive"
                            continue
                        certify(0<l<=min(o,c)<=max(o,c)<=h and 0<=base<=units and 0<=buy<=q and
                                .999*l*units<=q<=1.001*h*units,"B rate",sym,month,i)
                        self.open[sym][i],self.low[sym][i],self.close[sym][i]=o,l,c
                        valid+=1
            for p in range(prev+1,right):drops[sym,self.ts(p)]="absent"
            certify(valid==int(src["valid"]),"B number",sym,month)
        certify(len(seen)==343 and drops=={(r["symbol"],int(r["t"])):r["reason"] for r in csvrows("outages.csv")},"B gaps")
        for month,next_month in zip(self.edges[1:],self.edges[2:]):
            if all(all(self.open[s][self.index(month)-224:self.index(next_month)]) for s in self.symbols):
                self.strict.add(month)
        certify(self.strict=={r["month"] for r in csvrows("coverage.csv") if r["covered"]=="True"}
                and len(self.strict)==28,"B complete subset")

    def prepare(self):
        # Time j uses a slice ending at j-1 inclusive. Omission happens at lookup.
        for j in range(self.index(self.edges[1]),self.n,6):
            valid=[]
            ranks={}
            for s in self.symbols:
                y=self.close[s]
                if not all(y[j-168:j]):continue
                valid.append(s)
                wk=y[j-1]/y[j-168]-1
                recent=y[j-1]/y[j-73]-1
                if wk>0 and recent>0:ranks[s]=wk+recent/2
            self.choices[j]=(tuple(valid),tuple(sorted(ranks,key=lambda s:(-ranks[s],s))))

    def leader(self,i,exclude):
        active,ranks=self.choices[i]
        n=len(active)-(exclude in active)
        return n,next((s for s in ranks if s!=exclude),None) if n>=4 else None

    def periods(self):
        a,b=self.edges[1],self.edges[-1]
        yield ("full",a,b)
        for y in range(int(a[:4]),int(b[:4])+1):
            i,j=max(a,f"{y:04d}-01"),min(b,f"{y+1:04d}-01")
            if i<j:yield ("year",i,j)
        for i,j in zip(self.edges[1:],self.edges[2:]):yield ("month",i,j)
        if self.key=="B":
            yield ("half",a,"2022-02")
            yield ("half","2022-02",b)


def finance(amount,r,cost):
    bps,flat,sale=cost
    retention=((10_000-bps)/10_000)**2
    back=math.floor(amount*retention*r*sale)-flat
    gross=math.floor(amount*r)-amount
    out=amount+flat
    return dict(paid=out,received=back,raw=gross,net=back-out,friction=gross+out-back)


def pick_size(balance,fee):
    cents=(min(balance//10,820000)-fee-fee)//10000
    return min(62,cents)*10000 if cents>=42 else 0


def trace(m,rule,excluded,i,amount,symbol,end,params,balance,log):
    # One event-driven jump per purchase. No new order scan until this one resolves.
    start=i+1
    buys=m.open[symbol]
    lows=m.low[symbol]
    basis=buys[start]
    expiry=start+96
    quantity=0
    scheduled=None
    approval=None
    decimal_disagreement=0
    for t in range(start,end):
        renewed=False
        if rule=="renew" and t+1==expiry:
            active,winner=m.leader(t,excluded)
            cause="quorum" if active<4 else "none" if winner is None else "changed" if winner!=symbol else "boundary" if expiry+96>=end else "same"
            approval=dict(entry=m.ts(start),symbol=symbol,stake=amount,decision=m.ts(t),latest_bar=m.ts(t-1),
                          due=m.ts(expiry),leader=winner or "",observed=active,reason=cause,
                          approved=int(cause=="same"),effective=0,disposition="",cash=balance)
            log.append(approval)
        px=buys[t]
        if not px:
            if approval is not None:approval["disposition"]="missing_due" if t==expiry else "missing_review_hour"
            return t,dict(open_symbol=symbol,open_entry=m.ts(start),unpriced_at=m.ts(t),open_stake=amount,
                          open_extensions=quantity),decimal_disagreement
        if t==expiry:
            if approval is None or not approval["approved"]:
                if approval is not None:approval["disposition"]="sold"
                r,reason=px/basis,"time"
                break
            if not quantity:scheduled=finance(amount,px/basis,params)["net"]
            quantity+=1
            expiry+=96
            approval["effective"]=1
            approval["disposition"]="continued"
            renewed=True
            approval=None
        limit=basis*.85
        hit=lows[t]<=limit
        if abs(lows[t]-limit)<1e-12*basis:
            decimal_disagreement+=int(hit!=(D(str(lows[t]))<=D("0.85")*D(str(basis))))
        if hit:
            if approval is not None:approval["disposition"]="stop_before_due"
            if renewed:log[-1]["disposition"]="stop_at_due"
            r,reason=min(.85,px/basis),"stop"
            break
    else:raise ValueError("a position ran through the open endpoint")
    flow=finance(amount,r,params)
    return t,dict(decision=m.ts(i),symbol=symbol,entry=m.ts(start),exit=m.ts(t),reason=reason,stake=amount,
                  ratio=round(r,12),**flow,cash=balance+flow["received"],duration=t-start,extensions=quantity,
                  original_net=scheduled,extension_delta=None if scheduled is None else flow["net"]-scheduled),decimal_disagreement


def drop(rows,key,net,name):
    piles=collections.Counter()
    for row in rows:piles[key(row)]+=row["net"]
    best=max([0,*piles.values()])
    label=max((k for k,v in piles.items() if v==best and v>0),default="")
    gains=sum(max(0,p) for p in piles.values())
    return {name+"_name":label,name+"_amount":best,name+"_positive":gains,
            name+"_share_positive":round(best/gains,9) if gains else None,
            name+"_share_net":round(best/net,9) if net is not None and net>0 else None,
            "without_"+name:net-best if net is not None else None}


def path(m,a,b,rule,excluded,cost):
    cursor=a-1
    balance=peak=START
    draw=0
    first=None
    terms=dict(open_symbol="",open_entry=None,unpriced_at=None,open_stake=None,open_extensions=None)
    log=[]
    trades=[]
    stats=dict.fromkeys("reviews no_quorum no_pick busy too_late too_small missed_entry missing_histories".split(),0)
    decimal_issues=0
    for i in range(a,b,6):
        if terms["unpriced_at"] and i>cursor:break
        stats["reviews"]+=1
        n,symbol=m.leader(i,excluded)
        stats["missing_histories"]+=len(m.symbols)-int(bool(excluded))-n
        if n<4:stats["no_quorum"]+=1
        elif not symbol:stats["no_pick"]+=1
        elif i<=cursor:stats["busy"]+=1
        elif i+1+96>=b:stats["too_late"]+=1
        elif not (stake:=pick_size(balance,cost[1])):stats["too_small"]+=1
        elif not m.open[symbol][i+1]:stats["missed_entry"]+=1
        else:
            if first is None:first=(symbol,i+1,stake)
            balance-=stake+cost[1]
            cursor,event,issue=trace(m,rule,excluded,i,stake,symbol,b,cost,balance,log)
            decimal_issues+=issue
            if "unpriced_at" in event:
                terms=event
                continue
            balance+=event["received"]
            peak=max(peak,balance)
            draw=max(draw,peak-balance)
            trades.append(event)
    certify(all(r["disposition"] for r in log),"unfinished review")
    closed=sum(r["net"] for r in trades)
    net=closed if terms["unpriced_at"] is None else None
    certify(balance==START+closed-(terms["open_stake"]+cost[1] if terms["open_symbol"] else 0),"cash bridge")
    certify(sum(r["effective"] for r in log)==sum(t["extensions"] for t in trades)+(terms["open_extensions"] or 0),"continuations")
    distinct=0
    stop=-1
    for t in trades:
        if t["decision"]-168*G>stop:
            distinct+=1
            stop=t["exit"]
    summary=dict(**stats,**terms,sales=len(trades),wins=sum(r["net"]>0 for r in trades),symbols=len(set(r["symbol"] for r in trades)),
                 open_cash_cost=terms["open_stake"]+cost[1] if terms["open_symbol"] else 0,closed_net=closed,net=net,cash=balance,
                 draw=draw,stops=sum(r["reason"]=="stop" for r in trades),
                 paid=sum(r["paid"] for r in trades),received=sum(r["received"] for r in trades),
                 raw=sum(r["raw"] for r in trades),friction=sum(r["friction"] for r in trades),
                 renewal_reviews=len(log),approvals=sum(r["approved"] for r in log),extensions=sum(r["effective"] for r in log),
                 extended_sales=sum(r["extensions"]>0 for r in trades),closed_hours=sum(r["duration"] for r in trades),
                 close_100=trades[99]["exit"] if len(trades)>=100 else None,disjoint=distinct,
                 max_hours=max((r["duration"] for r in trades),default=0),
                 max_extensions=max((r["extensions"] for r in trades),default=0),
                 extended_wins=sum(r["extensions"]>0 and r["net"]>0 for r in trades),
                 extended_better=sum((r["extension_delta"] or 0)>0 for r in trades),
                 worse_gaps=sum(r["reason"]=="stop" and
                                m.open[r["symbol"]][(r["exit"]-m.anchor)//G] <
                                .85*m.open[r["symbol"]][(r["entry"]-m.anchor)//G] for r in trades),
                 renewals_to_100=sum(t["extensions"] for t in trades[:100]) if len(trades)>=100 else None,
                 **drop(trades,lambda r:str(r["exit"]),net,"sale"),
                 **drop(trades,lambda r:r["symbol"],net,"asset"),
                 **drop(trades,lambda r:ym(r["exit"]),net,"month"),decimal_issue=decimal_issues,
                 extension_delta=None if net is None else sum(r["extension_delta"] or 0 for r in trades))
    return dict(summary=summary,trades=trades,renewals=log),first


def benchmark(m,entry,final,cost):
    if not entry:return dict.fromkeys(("symbol","entry","exit","stake","missing_hours","first_gap","net","endpoint_net"))
    symbol,buy,n=entry
    p=m.open[symbol]
    gap=sum(not val for val in p[buy:final+1])
    first=next((m.ts(i) for i in range(buy,final+1) if not p[i]),None) if gap else None
    endpoint=finance(n,p[final]/p[buy],cost)["net"] if p[buy] and p[final] else None
    return dict(symbol=symbol,entry=m.ts(buy),exit=m.ts(final),stake=n,missing_hours=gap,first_gap=first,
                net=None if gap else endpoint,endpoint_net=endpoint)


def all_rows(m):
    for kind,left,right in m.periods():
        a,b=m.index(left),m.index(right)
        for label,cost in COSTS.items():
            initial=None
            for rule,omitted in [("fixed",""),("renew","")]+[("renew",s) for s in m.symbols]:
                rec,entry=path(m,a,b,rule,omitted,cost)
                row=dict(market=m.key,period=kind,start=left,end=right,rule=rule,scenario=label,omitted=omitted,
                         prior_coverage=left in m.strict if kind=="month" and m.key=="B" else None,**rec)
                if rule=="fixed":initial=entry
                if rule=="renew" and not omitted:
                    certify(entry==initial,"first purchase")
                    row["cash_change"]=0
                    row["btc"]=benchmark(m,("BTCUSDT",a+1,620000),b-1,cost)
                    row["first"]=benchmark(m,entry,b-1,cost)
                yield row


def replay():
    pin=HERE/"Frozen.json"
    orig=json.loads(pin.read_bytes())
    certify(orig["sealed"]==lock(),"check sealed sources")
    dest=HERE/"Independently-replayed.jsonl"
    h=hashlib.sha256()
    counts=collections.Counter()
    t0=now()
    with (dest.open("xb") if not dest.exists() else io.BytesIO()) as writer:
        discard=isinstance(writer,io.BytesIO)
        for k in TICKERS:
            m=Market(k)
            for row in all_rows(m):
                encoded=(json.dumps(row,separators=(",",":"),sort_keys=True)+"\n").encode("ascii")
                h.update(encoded)
                if not discard:writer.write(encoded)
                counts["all_paths"]+=1
                counts["base_paths"]+=int(not row["omitted"])
                counts["comparators"]+=int("first" in row)
                counts["decimal_stop_mismatches"]+=row["summary"]["decimal_issue"]
                counts["ledger_rows"]+=len(row["trades"])
                counts["renewal_reviews"]+=len(row["renewals"])
            del m
    certify(counts["all_paths"]==82*4*9 and counts["base_paths"]==82*4*2,"sample plan",counts)
    certify(sha(dest)==h.hexdigest() and orig["sealed"]==lock(),"changed binary")
    receipt=dict(pin=sha(pin),counts=dict(counts),sha256=h.hexdigest())
    persist(HERE/"Replay-receipt.json",receipt)
    print(t0,now(),receipt)


if __name__=="__main__":
    certify(sys.version_info[:2]==(3,12),"python")
    if sys.argv[1:]==["freeze"]:
        persist(HERE/"Frozen.json",dict(utc=now(),sealed=lock()))
        print("Independent code",sha(Path(__file__).resolve()),"Receipt",sha(HERE/"Frozen.json"))
    elif sys.argv[1:]==["replay"]:replay()
    else:raise ValueError("freeze or replay")
