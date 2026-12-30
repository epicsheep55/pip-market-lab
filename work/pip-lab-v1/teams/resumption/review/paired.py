"""After scoring, audit base versus timer using matched original entry, stake and name."""
import json
from model import HERE, Market, START, account, choices, compact, details, digest, iso, need, persist, play, validate_sources


def match(group,symbols,data):
    m=Market(symbols)
    start,end=m.index(m.edges[1]),m.n
    selection=choices(m,"")
    panels={}
    for mode in ("base","timer"):
        run=play(m,selection,start,end,"renew","standard",mode)
        details(m,run,end)
        key=f"{mode}|{group}|full|renew|standard|"
        expected={k:v for k,v in data[key].items() if k!="passive"}
        need(compact(m,run)==expected and not run["unknown"])
        panels[mode]=run
    base,timer=panels["base"],panels["timer"]
    matched=[]
    for x,y in zip(base["events"],timer["events"],strict=True):
        for field in ("decision","entry","symbol","stake","first_gap","extensions","paid"):
            need(x[field]==y[field],group,field,x,y)
        if x["first_gap"] is None:
            need(x["net"]==y["net"] and x["exit"]==y["exit"] and x["reason"]==y["reason"])
            continue
        need(x["reason"]=="forced" and y["reason"] in ("post_time","post_stop"))
        need(x["exit"]<=y["exit"])
        matched.append(dict(symbol=x["symbol"],entry=iso(m.ts(x["entry"])),gap=iso(m.ts(x["first_gap"])),
                            base=iso(m.ts(x["exit"])),timer=iso(m.ts(y["exit"])),timer_reason=y["reason"],
                            base_net=x["net"],timer_net=y["net"],advantage=x["net"]-y["net"]))
    delta=base["net"]-timer["net"]
    need(sum(r["advantage"] for r in matched)==delta)
    top=max(matched,key=lambda p:p["advantage"])
    return dict(priced_pairs=len(base["events"]),interrupted=len(matched),difference=delta,
                higher=sum(r["advantage"]>0 for r in matched),tied=sum(r["advantage"]==0 for r in matched),
                lower=sum(r["advantage"]<0 for r in matched),best=top["advantage"],
                difference_without_best=delta-top["advantage"],observations=matched)


if __name__=="__main__":
    validate_sources()
    report=json.loads((HERE/"receipt.json").read_bytes())
    need(digest(HERE/"independent.json")==report["independent"])
    runs=json.loads((HERE/"independent.json").read_bytes())["runs"]
    out={group:match(group,s,runs) for group,s in (("earlier","A"),("legacy","B"))}
    for group,v in out.items():
        print(group,{k:x for k,x in v.items() if k!="observations"})
    out.update(stage="postscore",script=digest(HERE/"paired.py"),source=digest(HERE/"receipt.json"))
    persist("paired.json",(json.dumps(out,indent=2,sort_keys=True)+"\n").encode())
