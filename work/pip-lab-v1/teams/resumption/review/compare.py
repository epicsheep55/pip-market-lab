"""Map the independent reconstruction to output tables and check each published value."""
from collections import Counter
from hashlib import sha256
import csv
import json
from model import HERE, TEST, compact, digest, need, packed, persist, prior_rows, scenarios
from reconstruct import ID, as_csv, ident, refkey, relevant, same, seal, source, tag


def records(name):
    with (TEST/(name+".csv")).open(encoding="utf8",newline="") as stream:
        yield from csv.DictReader(stream)


def key(row):
    return "|".join(row[x] for x in ID)


def keyed(name, identity):
    mapped={}
    for record in records(name):
        label=identity(record)
        need(label not in mapped,"duplicate",label)
        mapped[label]=record
    return mapped


def table_digest(name):
    states={}
    count=0
    for row in records(name):
        k=key(row)
        if k not in states:
            states[k]=sha256()
        states[k].update(packed(row))
        count+=1
    return count,{k:h.hexdigest() for k,h in states.items()}


def eq_digest(items, target, k, label):
    h=sha256()
    for item in items:
        h.update(packed(as_csv(item)))
    if h.hexdigest()!=target.pop(k,sha256().hexdigest()):
        actual=[row for row in records(label) if key(row)==k]
        for a,b in zip(actual,items,strict=True):
            same(a,b,(label,k))
        raise ValueError(("digest",label,k))


def expected_event(k,m,event):
    t=event
    columns=("symbol","reason","stake","paid","received","raw","net","friction","cash","extensions")
    return dict(**ident(k),**{s:t[s] for s in columns},decision=m.ts(t["decision"]),entry=m.ts(t["entry"]),
                exit=m.ts(t["exit"]),sale_at=m.ts(t["exit"]) if t["ratio"] is not None else None,
                ratio=round(t["ratio"],12) if t["ratio"] is not None else None,duration=t["exit"]-t["entry"],
                gap_count=t["gaps"],scheduled=m.ts(t["entry"]+96*(1+t["extensions"])))


def expected_gap(k,m,end,g,r):
    mode=ident(k)["mode"]
    def when(i):
        return m.ts(i) if i is not None else None
    outcome={"base":"forced","severe":"forced","loss":"writeoff","timer":"resume_timer"}[mode]
    missing=g["missing"]
    canceled=any(v["entry"]==g["entry"] and v["approved"] and not v["effective"]
                 and v["hour"]<=missing<=v["due"] for v in r["renewals"])
    return dict(**ident(k),symbol=g["symbol"],entry=m.ts(g["entry"]),stake=g["stake"],scheduled=m.ts(g["due"]),
                extensions=g["extensions"],first_gap=m.ts(missing),missing=g["absent"],restarts=g["restarts"],
                first_return=when(g["first"]),resumed=when(g["confirmed"]) if g["eligible"] else None,
                eligible=when(g["eligible"]),wait=(g["eligible"] or end)-missing,
                disposition=outcome if g["eligible"] else "unresolved",cash=g["cash"],
                closed_before=sum(e["exit"]<missing for e in r["events"]),cancelled_approval=int(canceled))


def expected_case(k,m,start,end,r,old):
    info=dict(**ident(k),start=old["start"],end=old["end"],original_gap=old["unpriced_at"],original_net=old["net"])
    e,c,open_lot=r["events"],r["counts"],r["unknown"]
    net=r["net"]
    for name in ("sales","entries","wins","ordinary","forced","postgap","sale_net","draw","open_hours",
                 "no_quorum","no_pick","busy","too_late","too_small","missed_entry","approvals","paid","received",
                 "raw","friction","extensions","disjoint","stake_hours","wait_hours","restarts"):
        info[name]=c[name]
    info.update(stops=c["stop"], writeoffs=c["writeoff"],net=net, closed_net=r["closed_net"],cash=r["cash"],
                reviews=c["reviews"]+c["suspended"],waiting_reviews=c["suspended"],
                worse_gaps=sum(x["reason"] in ("post_stop","stop") and x["ratio"]<.85 for x in e),
                renewal_reviews=len(r["renewals"]),
                extended_sales=sum(x["extensions"]>0 and x["ratio"] is not None for x in e),
                extension_net=sum(x["net"] for x in e if x["extensions"] and x["ratio"] is not None),
                close_100=r["close_100"],exposure_hours=c["duration"],max_hours=c["max_duration"],
                episodes=len(r["gaps"]),missing_hours=c["missing"],
                interrupted_net=sum(x["net"] for x in e if x["gaps"]))
    need(info["reviews"]==(end-start)//6)
    for col,attr in (("unpriced_at","missing"),("open_entry","entry"),("open_symbol","symbol"),
                     ("open_stake","stake"),("open_extensions","extensions")):
        value=open_lot[attr] if open_lot else None
        info[col]=m.ts(value) if value and attr in ("missing","entry") else value
    for category,a in r["concentration"].items():
        top,pool=a["amount"],a["positive"]
        info[category+"_amount"]=top
        info[category+"_name"]=a["name"]
        info[category+"_share_net"]=round(top/net,9) if net is not None and net>0 else None
        info[category+"_share_positive"]=round(top/pool,9) if pool else None
        info["without_"+category]=a["without"]
    return info


def screen(data,group):
    def run(mode="base",rule="renew",scenario="standard"):
        return data["|".join((mode,group,"full",rule,scenario,""))]
    def above(x,y=0):
        return x>y if x is not None and y is not None else None
    current=run()
    fixed=run(rule="fixed")["net"]
    n=current["net"]
    c=Counter(current["counts"])
    other={k:run(mode=k)["net"] for k in ("severe","loss","timer")}
    cost={k:run(scenario=k)["net"] for k in ("stress","lower","sale15")}
    ref={p["reference"]:p["net"] for p in current["passive"]}
    omit=[v["net"] for k,v in data.items() if k.startswith("base|"+group+"|full|renew|standard|")
          and not k.endswith("|")]
    need(len(omit)==7)
    lowest=None if None in omit else min(omit)
    checks={"priced_100":c["sales"]>=100, "renewed":c["extensions"]>0, "beat_cash":above(n),
            "beat_fixed":above(n,fixed), "beat_timer":above(n,other["timer"]),
            "positive_stress":above(cost["stress"]), "positive_sale15":above(cost["sale15"]),
            "positive_severe":above(other["severe"])}
    for dim in ("sale","asset","month"):
        checks["drop_"+dim]=above(current["concentration"][dim]["without"])
    checks["all_omissions"]=above(lowest)
    return dict(group=group,base=n,base_sales=c["sales"],base_forced=c["forced"],fixed=fixed,**other,**cost,
                strict_btc=ref["btc"],strict_first=ref["first"],worst_omission=lowest,
                positive_omissions=sum(above(v) is True for v in omit),unknown_omissions=omit.count(None),**checks,
                failed="|".join(k for k,v in checks.items() if v is False),
                unknown="|".join(k for k,v in checks.items() if v is None),
                conditional_pass=all(checks.values()),survives_loss=above(other["loss"]),
                above_btc=above(n,ref["btc"]),above_first=above(n,ref["first"]))


def main():
    program=source()
    need(program=="f65ac7b02a84d08e822cfdfbddc977837c21946bc89f0ff544cf5afc9945ede2")
    independent=HERE/"independent.json"
    need(digest(independent)=="009a63a0dce23c2f358bd25b24004ac36ce3f0b99d2c61e1417955b21906b11a")
    document=json.loads(independent.read_bytes())
    need(document["frozen"]==seal() and document["code"]==program)
    data=document["runs"]
    proof=json.loads((TEST/"Receipt.json").read_bytes())["sealed"]
    need(proof["source"]==program)
    for field,item in proof["files"].items():
        need(digest(TEST/field)==item["sha256"],field)
    prior={tag(row):row for row in prior_rows("cases") if relevant(row)}
    events,ledger=table_digest("events")
    gaps,breaks=table_digest("gaps")
    passive=keyed("passive",refkey)
    cases=keyed("cases",key)
    tests=keyed("screen",lambda row:row["group"])
    rows={"events.csv":events,"gaps.csv":gaps,"passive.csv":len(passive),"cases.csv":len(cases),
          "screen.csv":len(tests)}
    need(rows=={name:item["rows"] for name,item in proof["files"].items()})
    need(data.keys()==cases.keys())
    for group in ("earlier","legacy"):
        same(tests.pop(group),screen(data,group),group)
    seen=Counter()
    identifiers=set()
    reports=Counter()
    for k,m,start,end,r in scenarios():
        observed=data[k]
        reconstructed=compact(m,r)
        need(reconstructed=={x:y for x,y in observed.items() if x!="passive"},"independent drift",k)
        old=prior[k.split("|",1)[1]]
        same(cases.pop(k),expected_case(k,m,start,end,r,old),k)
        eq_digest([expected_event(k,m,e) for e in r["events"]],ledger,k,"events")
        entries=[expected_gap(k,m,end,g,r) for g in r["gaps"]]
        eq_digest(entries,breaks,k,"gaps")
        for v in entries:
            identifiers.add((v["group"],v["symbol"],v["first_gap"]))
            reports.update(canceled=v["cancelled_approval"],restarts=v["restarts"])
        seen.update(e["reason"] for e in r["events"])
        if k.startswith("base|"):
            for ref in observed.get("passive",[]):
                same(passive.pop(refkey(ref)),{x:y for x,y in ref.items() if not x.endswith("_utc")},k)
    need(not any((ledger,breaks,passive,cases,tests)))
    out=dict(code=digest(HERE/"compare.py"),source=program,primary=digest(TEST/"Receipt.json"),
             independent=digest(independent),checked=rows,prior=document["controls"],
             events=seen,unique_first_gap_symbols_and_hours=len(identifiers),interruption_counts=reports,
             unresolved=sum(x["net"] is None for x in data.values()))
    persist("receipt.json",(json.dumps(out,indent=2,sort_keys=True)+"\n").encode())
    print(json.dumps(out,indent=2))


if __name__=="__main__":
    main()
