"""Signed entry arithmetic, without any second observation. Never run a data reader."""
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path
import json,runpy

HERE=Path(__file__).resolve().parent
CHALLENGE=HERE.parent
OPERATOR=CHALLENGE.parents[1]/"operator/paper"
ENTRY="eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379"
SELECTION="299545453c6ecaeaf7c8c16792bfabc91c87d2e9851aa9afd9c37ffd67b324c7"
READER="f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03"
LOCK="d88e4a8cb0702f2e42d0561be8b150ef19a9a5782f542ae861a6146fb2265cca"


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def read(p,pin):
    data=p.read_bytes()
    need(sha256(data).hexdigest()==pin,p.name)
    return data


def reproduce():
    pins=json.loads(read(CHALLENGE/"Initial.json","ec55cb019a81e2af30ff24d773a18208577673c3f3642a463a649a70b42f96fa"))
    for name,pin in pins.items():
        read(CHALLENGE/name,pin)
    m=runpy.run_path(str(CHALLENGE/"cashflow.py"))
    data=read(OPERATOR/"Entry.json",ENTRY)
    entry=m["packet"](data,ENTRY,"entry",READER)
    raw=json.loads(data,parse_float=D)
    selection=json.loads(read(OPERATOR/"Selection.json",SELECTION))
    need(selection["research_only"] is True and selection["orders"]==0 and selection["mode"]=="entry"
        and selection["observation_sha256"]==entry.digest and selection["seen"]==entry.receipt,"evidence")
    passed={r["symbol"] for r in selection["rows"] if r["accepted"] is True}
    by_spread=sorted(entry.quotes,key=lambda s:(entry.quotes[s].spread_bp,s))
    need(len(passed)==5 and passed==set(entry.quotes) and selection["passed"]==by_spread,"eligibility")
    tagged=raw["news_page"]["news"]
    need(not entry.news_withheld and selection["news"]["complete_page"] is True and
         len({r["id"] for r in tagged})==len(tagged)==8,"page")
    seen=m["utc_ns"](raw["news_seen"])
    observed=m["utc_ns"](entry.receipt)
    valid=set()
    count=0
    for r in tagged:
        need(type(r["id"])is int and r["id"]>0 and r["source"] in ("fiscal.ai","benzinga"),"news id")
        created=m["utc_ns"](r["created_at"])
        updated=m["utc_ns"](r["updated_at"])
        if observed-86400*10**9<=created<=updated<=seen<=observed:
            valid.update(r["symbols"])
            count+=int("AAPL" in r["symbols"])
    need(count==selection["news"]["tags"]["AAPL"]==2,"tagged coverage")
    def first(names):
        return min(names,key=lambda s:(entry.quotes[s].spread_bp,s))
    all_pick,news_pick=first(passed),first(passed & valid)
    need(selection["picks"]=={"all":all_pick,"tagged":news_pick} and all_pick==news_pick=="AAPL","frozen names")
    opened=m["fix"](entry,all_pick,news_pick,synthetic=False)
    need(m["seal"](opened)==LOCK,"quantity seal")
    return m,opened,entry.quotes[all_pick],count


def verify():
    m,opened,p,count=reproduce()
    need(p.ask==F("340.06") and p.bid==F("340.03") and p.a_size==p.b_size==40,"price identity")
    levels=[]
    for bps in (5,20):
        rate=F(bps,10000)
        rows={r.kind:r for r in opened.rows if r.group=="all" and r.bps==bps}
        for name,r in rows.items():
            mate=next(q for q in opened.rows if q.kind==name and q.group=="news" and q.bps==bps)
            need(r._replace(group="news")==mate,"common exposure")
        large,tiny,blocked=(rows[k] for k in ("large","dollar","capped"))
        # An independent integer-cent inequality pins the last affordable microshare.
        micro=390000*1000000//34006
        need(micro==11468564 and 34006*micro<=390000*1000000<34006*(micro+1),"micro boundary")
        need(large.quantity==F(micro,1000000) and large.quantity<=p.a_size,"fixed quantity")
        need(tiny.quantity==F(100,34006) and tiny.gross==1 and not blocked.quantity and blocked.spare==8,"small")
        for r in (large,tiny):
            need(r.gross==r.quantity*F(34006,100) and r.fee==r.gross*rate and
                 r.spare+r.gross*(1+rate)==r.initial,"opening reserve")
        threshold=F(34006*(10000+bps),100*(10000-bps))
        cent=ceil(threshold*100)
        decimal6=ceil(threshold*1000000)
        def gain(bid,r):
            return r.quantity*bid*(1-rate)-r.gross-r.fee
        for r in (large,tiny):
            need(gain(threshold,r)==0,"exact threshold")
            for top,unit in ((cent,100),(decimal6,1000000)):
                need(gain(F(top-1,unit),r)<0<=gain(F(top,unit),r),"neighbor")
        levels.append(dict(bps=bps,exact_bid=str(threshold),bid_rounded_usd=m["decimal"](threshold),
            first_sufficient_microdollar_usd=m["decimal"](F(decimal6,1000000)),
            first_sufficient_cent_usd=format(D(cent)/100,".2f"),minimum_displayed_bid_for_large=ceil(large.quantity),
            minimum_displayed_bid_for_notional=ceil(tiny.quantity)))
    return dict(research_only=True,orders=0,actual_trades=0,simulated_sales=0,
        known_realized_pnl_usd=None,selection_sha256=SELECTION,reader_sha256=READER,
        opening_seal=LOCK,original=m["opening_receipt"](opened),eligible_aapl_tags=count,
        source_time=p.stamp,age_ns=m["utc_ns"](opened.receipt)-m["utc_ns"](p.stamp),
        spread_bp=m["decimal"](p.spread_bp),single_underlying=True,break_even=levels)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
