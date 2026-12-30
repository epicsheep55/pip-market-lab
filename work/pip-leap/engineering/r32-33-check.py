"""Offline replication of released public-04 only. No underlying source reads."""
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext
from pathlib import Path
from statistics import median
import hashlib
import json
import re

getcontext().prec = 80
HERE=Path(__file__).resolve().parent
PIN="ed4709251a6c82f3f7564b22e850b6c03eab1bb1ec2b9ef7145dbfa018a5e725"
ROW_FIELDS=set("absent_peers ask asset bid category comparison count drift entry_gate gross later_bid minimum net peers quote resale_gate self_draw slot status stress volume yes".split())
SUMMARY_FIELDS=set("above above_starts assets before comparison drift drop_best empty first missing net net_median outcomes paired peers priced_self_draws purchase remove_asset resale second selected self_draws starts stress symbols wave3 wave6".split())
METRICS=("gross","net","drift","stress")
DIRECT={"cash","score10","score11","score12"}
GROUPS=DIRECT | {"random","rank","multiRank","clearedMean","10vs9","10vs9Nearest","11vs9","12vs9"}


def require(c,why):
    if not c:
        raise ValueError(why)


def unique(pairs):
    out={}
    for k,v in pairs:
        require(k not in out,"duplicate key")
        out[k]=v
    return out


def parse(buf):
    def bad(_):
        raise ValueError("invalid number")
    return json.loads(buf.decode("utf-8"),object_pairs_hook=unique,parse_float=D,parse_constant=bad)


def released(filename,pin):
    buf=(HERE.parent/"architecture"/"handoffs"/filename).read_bytes()
    require(hashlib.sha256(buf).hexdigest()==pin,"untrusted digest")
    return parse(buf)


def numeric(x):
    return type(x) in (D,int) and D(x).is_finite()


def check(observed,reference,tol="5.1e-11"):
    if reference is None:
        require(observed is None,"not null")
    else:
        require(numeric(observed) and abs(D(observed)-reference)<=D(tol),("mismatch",observed,reference,tol))


def mean(v):
    return sum(v,D(0))/len(v) if v else None


def grouped(rows,k="net"):
    slots=defaultdict(list)
    for r in rows:
        if r["status"]=="priced":
            slots[r["slot"]].append(D(r[k]))
    return {str(i):mean(x) for i,x in slots.items()}


def key(r):
    return r["slot"],r["category"],r["asset"],r["quote"]


def audit(p):
    require(set(p)==set("allocation comparisons expected_observations fully_cleared net_method observed origin records sources starts".split()),"packet shape")
    require((p["starts"],p["observed"],p["expected_observations"],p["allocation"])==(4,8,8,"0.82"),"release counts")
    require(len(p["sources"])==len(set(p["sources"]))==8 and all(re.fullmatch("[0-9a-f]{64}",h) for h in p["sources"]),"manifest")
    memberships=defaultdict(dict)
    facts={}
    for r in p["records"]:
        require(set(r)==ROW_FIELDS,"row shape")
        c=r["comparison"]
        require(c in GROUPS and key(r) not in memberships[c],"comparison collision")
        require(type(r["slot"]) is int and 0<=r["slot"]<4 and type(r["count"]) is int and type(r["yes"]) is int and 10<=r["yes"]<=12,"strict integer")
        require(r["quote"]=="USDT" and re.fullmatch("[A-Z0-9]+USDT",r["asset"]) and re.fullmatch("[a-z]+",r["category"]),"name")
        require(all(numeric(r[k]) and r[k]>0 for k in ("ask","bid","later_bid","minimum","volume")) and r["bid"]<=r["ask"],"book")
        require(r["entry_gate"]==r["resale_gate"]=="too_high" and r["minimum"]==5 and D(".82")*r["later_bid"]/r["ask"]<5,"floor")
        shared=tuple(r[k] for k in "ask bid later_bid minimum volume yes entry_gate resale_gate".split())
        require(facts.setdefault(key(r),shared)==shared,"disputed book")
        peers=r["peers"].split()
        require(" ".join(peers)==r["peers"] and not r["absent_peers"] and len(peers)==len(set(peers))==r["count"],"peer count")
        require(r["self_draw"] is (c=="random" and peers==[r["asset"]]),"random self")
        memberships[c][key(r)]=r
        if r["status"]=="no_peer":
            require("vs9" in c and not peers and all(r[m] is None for m in METRICS),"null state")
            continue
        require(r["status"]=="priced" and bool(peers)==(c not in DIRECT) and all(numeric(r[m]) for m in METRICS),"priced state")
        if c in DIRECT:
            q=D(r["later_bid"])/r["ask"]
            for field,v in zip(METRICS,(100*(q-1),100*(q*D(".998")-1),
                                        100*(D(r["later_bid"])/r["bid"]-1),100*(q*D(".995")-1))):
                check(r[field],v,"5.01e-13")
        else:
            check(r["net"],r["gross"]*D(".998"),"1e-12")
            check(r["stress"],r["gross"]*D(".995"),"1e-12")
            if peers==[r["asset"]]:
                require(all(r[m]==0 for m in METRICS),"nonzero singleton")
    cash=memberships["cash"]
    require(len(cash)==14 and set(cash)==set(facts) and len(p["records"])==94,"coverage")
    for c in ("rank","random","clearedMean"):
        require(set(memberships[c])==set(cash),"role missing")
    for c in ("score10","score11","score12","10vs9","10vs9Nearest","11vs9","12vs9"):
        require(set(memberships[c])=={k for k,r in cash.items() if str(r["yes"]) in c},"score cohort")
    require(set(memberships["multiRank"])=={k for k,r in memberships["rank"].items() if r["count"]>1},"subset")
    require(len(p["comparisons"])==len(GROUPS) and {v["comparison"] for v in p["comparisons"]}==GROUPS,"summary coverage")
    for v in p["comparisons"]:
        require(set(v)==SUMMARY_FIELDS,"summary schema")
        rows=list(memberships[v["comparison"]].values())
        ok=[r for r in rows if r["status"]=="priced"]
        y=grouped(ok)
        values=list(y.values())
        symbols=sorted({r["asset"] for r in ok})
        counts=dict(above=sum(r["net"]>0 for r in ok),above_starts=sum(x>0 for x in values),
                    assets=len(symbols),empty=4-len(y),paired=len(ok),peers=len(ok),
                    priced_self_draws=sum(r["self_draw"] for r in ok),selected=len(rows),
                    self_draws=sum(r["self_draw"] for r in rows),starts=len(y))
        require(all(type(v[k]) is int and v[k]==n for k,n in counts.items()),("counts",v["comparison"],counts))
        require(v["purchase"]==v["resale"]=={"too_high":len(rows)} and v["symbols"]==symbols,"gate or symbols")
        require(v["missing"]==Counter(r["status"] for r in rows if r["status"]!="priced"),"missing")
        require(set(y)==set(v["outcomes"]),"time keys")
        for k,x in y.items():
            check(v["outcomes"][k],x,"5.51e-12")
        for f,m in (("net","net"),("before","gross"),("stress","stress"),("drift","drift"),("first","net")):
            check(v[f],mean(list(grouped(ok,m).values())))
        check(v["net_median"],median(values) if values else None)
        check(v["drop_best"],mean(sorted(values)[:-1]))
        require(set(v["remove_asset"])==set(symbols),"asset keys")
        for s in symbols:
            check(v["remove_asset"][s],mean(list(grouped([r for r in ok if r["asset"]!=s]).values())))
        require(all(v[f] is None for f in ("wave3","wave6","second")),"unexpected wave")
    rng=list(memberships["random"].values())
    priced=[r for r in p["records"] if r["status"]=="priced"]
    return {"memberships":len(p["records"]),"priced":len(priced),"zeros":sum(r["net"]==0 for r in priced),
        "cash":len(cash),"assets":len({k[2] for k in cash}),"groups":len(GROUPS),
        "equal_random":mean(list(grouped(rng).values())),"pooled_random":mean([r["net"] for r in rng]),
        "cash_max":max(D(".82")*r["later_bid"]/r["ask"] for r in cash.values())}


if __name__=="__main__":
    from copy import deepcopy
    p=released("public-04.json",PIN)
    print(audit(p))
    for changed in (dict(count=False),dict(status="no_peer"),dict(ask=D("467.100000000000001")),
                    dict(net=0),dict(extra=True),dict(minimum=1),dict(self_draw=True)):
        x=deepcopy(p)
        x["records"][0].update(changed)
        try:
            audit(x)
        except ValueError:
            continue
        raise AssertionError(changed)
    print("Seven malformed variants rejected.")
