"""Post-score attribution and renewal-clock challenge, with no new decision rule."""
from collections import Counter, defaultdict
import json
from independent import (EDGES,HERE,Market,attribution,compressed,digest,iso,need,nominations,
                         references,replay,save,verified,windows)


def clock(events, start):
    if len(events)<100:
        return None
    sample=events[:100]
    continuations=sum(x["renewals"] for x in sample)
    scheduled=99*102+97+96*continuations
    cut=sum(96*(x["renewals"]+1)-x["held"] for x in sample if x["reason"]=="stop")
    spacing=sum((b["decision"]-a["exit"])//3600-5 for a,b in zip(sample,sample[1:]))
    initial=(sample[0]["decision"]-start)//3600
    actual=(sample[-1]["exit"]-start)//3600
    need(actual==scheduled+initial+spacing-cut)
    return dict(sale_100=iso(sample[-1]["exit"]),renewals=continuations,scheduled=scheduled,
                first_wait=initial,spacing_adjustment=spacing,stop_reduction=cut,actual=actual)


def main():
    source=verified()
    f=HERE/"independent.json"
    need(digest(f)=="a281134c470c0e7cc799d84cfda9f41cc5ae6cc33b0e83ea32ac52b1ca820a25")
    sealed=json.loads(f.read_bytes())["runs"]
    full={}
    sightings=defaultdict(list)
    for g in EDGES:
        m=Market(g)
        table=nominations(m,"")
        for window,(a,b) in windows(g).items():
            left,right=m.index(a),m.index(b)
            for rule in ("fixed","renew"):
                key=f"{g}|{window}|{rule}|standard|"
                r=replay(m,left,right,table,rule,"standard")
                attribution(m,r,"standard")
                if rule=="renew":
                    r["passive"]=references(m,left,right,r,"standard")
                need(compressed(r)==sealed[key])
                if window=="full":
                    full[g+"|"+rule]=dict(clock=clock(r["sales"],m.when(left)))
                if rule!="renew":
                    continue
                changed=[x for x in r["sales"] if x["renewals"]]
                by_symbol=Counter()
                for e in changed:
                    trade=(e["symbol"],iso(e["entry"]),iso(e["exit"]),e["stake"],e["net"],
                           e["original_net"],e["extension_delta"])
                    sightings[trade].append(g+"|"+window)
                    by_symbol[e["symbol"]]+=e["extension_delta"]
                if window=="full":
                    strongest=max(changed,key=lambda x:x["extension_delta"])
                    delta=sum(by_symbol.values())
                    need(delta==r["first_difference"])
                    full[g+"|"+rule].update(continued=len(changed),by_symbol=by_symbol,delta=delta,
                                            largest=strongest,
                                            remaining_delta=delta-strongest["extension_delta"],
                                            continued_better=sum(e["extension_delta"]>0 for e in changed),
                                            delta_excluding_ZEC_rows=delta-by_symbol["ZECUSDT"])
        del m
    peak=max((trade for trade, keys in sightings.items() if "majors|full" in keys),key=lambda x:x[-1])
    repeated=sightings[peak]
    detail=dict(source=source, independent=digest(f), review=digest(HERE/"receipt.json"),
                code=digest(HERE/"timing.py"),full=full, repeated_trade=peak,repeated_windows=repeated)
    save("timing.json",(json.dumps(detail,sort_keys=True,indent=2)+"\n").encode())
    print(json.dumps(detail,indent=2))


if __name__=="__main__":
    main()
