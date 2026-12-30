"""PIP-47. Use the PIP-45 replay functions unchanged with PIP-36 and PIP-17 history."""
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import hashlib
import json
import sys
from seal import HERE,FRESH,LEGACY,OUT,read,check,sealed,digest,snap,canonical
from markets import History,SYMBOLS,windows,engine,iso,H
import panels


class Table(engine.Table):
    """Write once, then regenerate and compare each CSV stream without replacing files."""
    def __init__(self,name,stack,write):
        self.path=OUT/(name+".csv")
        check(self.path.resolve()==self.path,"output path")
        self.output=stack.enter_context(self.path.open("xb")) if write else None
        self.hash=hashlib.sha256()
        self.writer=None
        self.rows=0


def controls(group):
    by_case={}
    if group=="earlier":
        r=read(FRESH/"trial01"/"rule-10.json")
        check(r["arm"]==10,"earlier rule")
        for t in r["all"]+r["years"]+r["monthly"]:
            if t["delay"]!=1 or t["cost"] not in engine.COSTS:continue
            window={"all":"full","year":"year-"+t["start"][:4],"month":"month-"+t["start"]}[t["period"]]
            by_case[window,t["cost"]]=t
        check(len(by_case)==51,"prior windows")
        return by_case,r["selected"]
    with (LEGACY/"results"/"monthly.jsonl").open("rb") as file:
        for raw in file:
            t=json.loads(raw)
            if t["id"]!=10:continue
            check(t["mood_lag_days"]==1,"legacy controls")
            by_case["month-"+t["start"],t["scenario"]]=t
    check(len(by_case)==56,"legacy windows")
    return by_case,None


def compare_prior(group,previous,row,ledger,btc):
    check(all(previous[k]==row[k] for k in ("start","end","net","wins","draw")) and previous["n"]==row["sales"],
          "fixed result mismatch",group,row["window"],row["scenario"])
    if group=="legacy":
        engine.compare_archive(previous,row,ledger)
        check(previous["hold_btc"]==btc["net"] and previous["exact_cost"]==row["friction"],"legacy comparator")
    else:
        keys=("decision","symbol","entry","exit","reason","stake","net","cash","friction")
        check(previous["sales"]==[[t[k] for k in keys] for t in ledger],"earlier sales")
        check(previous["closed"]==row["closed_net"] and previous["fees"]==row["friction"],"earlier costs")
        check(previous["btc"]==btc["net"] and previous["btc_endpoints"]==btc["endpoint_net"],"earlier comparator")
        if previous["gap"]:
            e=previous["gap"]
            check((e["symbol"],e["entry"],e["amount"],e["unknown"])==
                  (row["open_symbol"],row["open_entry"],row["open_stake"],row["unpriced_at"]),"earlier unresolved")
        else:check(row["unpriced_at"] is None,"extra unpriced")


def label(r):
    if r["unpriced_at"] is not None:
        due=r["open_entry"]+(1+r["open_extensions"])*96*H
        return "missing_exit" if r["unpriced_at"]==due else "missing_held"
    if r["sales"]:return "priced"
    if r["no_quorum"]==r["reviews"]:return "no_quorum"
    if r["no_quorum"]+r["no_pick"]==r["reviews"]:return "no_signal"
    if r["missed_entry"]:return "entry_unavailable"
    return "no_entry"


def account(x,a,b,case,r,ledger,votes):
    check(r["cash"]==engine.START+r["closed_net"]-((r["open_stake"] or 0)+(case[1] if r["open_stake"] else 0)),"cash")
    check(r["reviews"]<=(b-a)//6 and (r["unpriced_at"] is not None or r["reviews"]==(b-a)//6),"reviews")
    crossings=0
    for t in ledger:
        check(x.mark(a)<=t["decision"]==t["entry"]-H and t["entry"]<=t["exit"]<x.mark(b),"entry")
        check(t["decision"]%(6*H)==0 and t["duration"]<=(1+t["extensions"])*96,"clock")
        check(t["duration"]==(1+t["extensions"])*96 if t["reason"]=="time" else t["duration"]<(1+t["extensions"])*96,"scheduled exit")
        first=(t["entry"]-x.start)//H
        end=(t["exit"]-x.start)//H
        x.check_stop(x.symbols.index(t["symbol"]),first,end+int(t["reason"]=="stop"))
        crossings+=int(iso(t["entry"])[:4]!=iso(t["exit"])[:4])
    if r["open_entry"]:
        x.check_stop(x.symbols.index(r["open_symbol"]),(r["open_entry"]-x.start)//H,(r["unpriced_at"]-x.start)//H)
    for v in votes:
        check(v["latest_bar"]+H==v["decision"]==v["due"]-H and v["due"]<x.mark(b),"renewal clock")
        check(not v["effective"] or v["approved"] and v["due"]+96*H<x.mark(b),"late approval")
    return dict(status=label(r),cross_year_sales=crossings,
                open_crossed_year=int(iso(r["open_entry"])[:4]!=iso(r["unpriced_at"])[:4]) if r["open_entry"] else 0,
                last_settled_cash=engine.START+r["closed_net"],open_fee=case[1] if r["open_stake"] else 0,
                remaining_reviews=(b-a)//6-r["reviews"],continued_positions=r["extended_sales"]+int(bool(r["open_extensions"])),
                unpriced_utc=iso(r["unpriced_at"]),open_utc=iso(r["open_entry"]),close_100_utc=iso(r["close_100"]))


def compare(group,window,paths,holds):
    # Reuse the exact gate mechanics and label the replacement BTC benchmark explicitly.
    translated={"sol":holds["btc"],"first":holds["first"]}
    result=engine.evaluate(group,window,paths,translated)
    renamed={k.replace("_sol","_btc"):v for k,v in result.items()}
    for name in ("failures","undefined"):renamed[name]=renamed[name].replace("_sol","_btc")
    renamed.pop("original_gate")
    return renamed


def run(write):
    seal=sealed()
    check(engine.START==8_000_000 and engine.LIMIT==620_000 and tuple(engine.COSTS)==("standard","stress","lower","sale15"),"costs")
    started=snap()
    check(read(HERE/"Code.json")["utc"]<=started,"code not yet sealed")
    if write:OUT.mkdir()
    check(OUT.resolve()==OUT and OUT.is_dir(),"results")
    summary={}
    tables=("windows","cases","trades","renewals","passive","comparisons","annual","monthly","gaps","cross_year")
    with ExitStack() as stack:
        out={k:Table(k,stack,write) for k in tables}
        for group in SYMBOLS:
            x=History(group)
            metadata=dict(symbols=x.symbols,rows=[sum(mask) for mask in x.valid],hours=x.n,
                          tape_sha256=hashlib.sha256(x.buf).hexdigest(),six_hour_reviews=len(x.reviews),
                          strict_legacy_months=sum(x.strict.values()) if x.strict else None)
            prior,selected=controls(group)
            if selected is not None:
                for rec,(i,(observed,ranks)) in zip(selected,x.reviews.items(),strict=True):
                    check(rec==[i,ranks[0] if len(observed)>=4 and ranks else None],"prior selection")
            counts=Counter()
            monthly=[]
            for window,left,right in windows(group):
                a,b=x.index(left),x.index(right)
                context=dict(group=group,window=window)
                details=dict(start=left,end=right,strict_legacy=x.strict.get(left) if window.startswith("month-") else None)
                out["windows"].add(dict(**context,**details,**x.describe(a,b)))
                paths,holds={},{}
                for scenario,case in engine.COSTS.items():
                    btc=engine.passive(x,a+1,b-1,x.symbols.index("BTCUSDT"),engine.LIMIT,case)
                    for rule,omit in [("fixed",None),("renew",None)]+[("renew",j) for j in range(7)]:
                        omitted=x.symbols[omit] if omit is not None else ""
                        key=dict(**context,rule=rule,scenario=scenario,omitted=omitted)
                        r,ledger,votes,first=engine.replay(x,a,b,rule,case,omit)
                        extra=account(x,a,b,case,r,ledger,votes)
                        row=dict(**key,**details,**r,**extra)
                        paths[rule,scenario,omitted]=row
                        if rule=="fixed" and (window,scenario) in prior:
                            previous=prior.pop((window,scenario))
                            compare_prior(group,previous,row,ledger,btc)
                            counts["controls"]+=1
                            counts["fixed_sales_checked"]+=len(ledger)
                        if rule=="renew" and not omitted:
                            first_hold=engine.passive(x,first[0],b-1,first[1],first[2],case) if first else dict.fromkeys(btc)
                            for name,p in (("btc",btc),("first",first_hold)):
                                holds[scenario,name]=p
                                out["passive"].add(dict(**context,scenario=scenario,reference=name,**p,
                                    entry_utc=iso(p["entry"]),exit_utc=iso(p["exit"]),gap_utc=iso(p["first_gap"])))
                        out["cases"].add(row)
                        for t in ledger:
                            event=dict(**key,**t,entry_utc=iso(t["entry"]),exit_utc=iso(t["exit"]))
                            out["trades"].add(event)
                            if event["entry_utc"][:4]!=event["exit_utc"][:4]:
                                out["cross_year"].add(event)
                        for v in votes:out["renewals"].add(dict(**key,**v,review_utc=iso(v["decision"])))
                        if r["open_entry"]:
                            out["gaps"].add(dict(**key,**{k:row[k] for k in ("status","sales","closed_net","cash","open_stake",
                                    "open_fee","open_symbol","open_utc","unpriced_utc","open_extensions","remaining_reviews")}))
                        if not omitted and (window=="full" or window.startswith(("year-","phase-"))):
                            panels.annual(out["annual"],key,ledger,row)
                out["comparisons"].add(dict(**compare(group,window,paths,{n:holds["standard",n] for n in ("btc","first")}),**details))
                if window.startswith("month-"):
                    monthly.append((left,details["strict_legacy"],paths,holds))
            check(not prior,"unmatched controls")
            panels.monthly(out["monthly"],group,monthly)
            metadata.update(counts)
            metadata["decimal_touch_mismatches"]=sorted(x.touch_mismatches)
            metadata["window_count"]=len(list(windows(group)))
            summary[group]=metadata
            del x
    check(sealed()==seal,"frozen source changed")
    files={name:table.receipt() for name,table in out.items()}
    check(files["cases"]["rows"]==82*36 and files["passive"]["rows"]==82*8,"declared tests")
    receipt=dict(experiment="PIP-47",source_seal=seal,groups=summary,files=files,scenarios_independent=False,live=False)
    proof=OUT/"Receipt.json"
    if write:
        with proof.open("xb") as f:f.write(canonical(dict(started=started,finished=snap(),sealed=receipt)))
    check(canonical(read(proof)["sealed"])==canonical(receipt),"results changed")
    print("PIP-47",("wrote" if write else "verified"),digest(proof),summary,files["cases"]["rows"])


if __name__=="__main__":
    check(sys.argv[1:] in (["run"],["verify"]),"run or verify")
    run(sys.argv[1]=="run")
