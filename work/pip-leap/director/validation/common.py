"""Exploratory common-calendar falsification. No changes to earlier ledgers or candidates."""
from engine import RULES,SYMS,OPENING,run,make_signals
from transfer import build,ASSETS,stamp
from verify import HERE,load
from collections import Counter
from random import Random
from statistics import fmean
from fractions import Fraction as F
from datetime import datetime,timezone
from hashlib import sha256
import json

START=stamp(2025,2)
END=stamp(2026,8)
N=(END-START)//86400
assert N==546
FACT=F(998,1002)

def blocks(changes,width,number,paths=10_000):
    n=len(changes)
    times,short=divmod(n,width)
    assert width<=n
    def samples(length):
        x=changes+changes[:length]
        return [sum(x[j:j+length]) for j in range(n)]
    draws=samples(width)
    tail=samples(short) if short else None
    rnd=Random(370100+number*100+width)
    pathsums=[]
    for _ in range(paths):
        total=sum(draws[rnd.randrange(n)] for _ in range(times))
        if tail:total+=tail[rnd.randrange(n)]
        pathsums.append(total)
    pathsums.sort()
    q=paths//160
    return [pathsums[q],pathsums[-1-q]]

def bounds(books):
    reference=books["BTC"]
    s=(START-reference[0].t)//3600
    e=s+N*24
    assert s>=224 and reference[s].t==START and reference[e-1].t+3600==END
    return s,e

def summarize_probe(rows):
    if not rows:return {"count":0}
    names=Counter(r[0] for r in rows)
    raw=fmean(x[1] for x in rows)
    matched=fmean(x[2] for x in rows)
    return dict(count=len(rows),names=dict(names),
                raw_mean_bp=round(1e4*(raw-1),5),
                market_mean_bp=round(1e4*(matched-1),5),
                rank_excess_bp=round(1e4*(raw-matched),5),
                selected_net_mean_bp=round(1e4*(raw*float(FACT)-1),5),
                market_net_mean_bp=round(1e4*(matched*float(FACT)-1),5))

def panel(books,assets):
    s,e=bounds(books)
    signals=make_signals(books,s,e,assets)
    results={}
    paths={}
    probes={}
    sale_clock={}
    sensitivity={"primary":{},"higher_delayed_stopped":{"bps":50,"lag":2,"stop_all":True},
                 "adverse":{"stress":True}}
    for rule in RULES:
        by_case={}
        for case,kw in sensitivity.items():
            output,trades,marks=run(books,signals,s,e,rule,universe=assets,**kw)
            output["without_largest_positive_asset"]=output["net"]-max([0]+list(output["by_asset"].values()))
            by_case[case]=output
            if case=="primary":
                daily=[OPENING]+marks[23::24]
                paths[rule]=[v-u for u,v in zip(daily,daily[1:])]
                assert len(paths[rule])==N and sum(paths[rule])==output["net"]
                sale_clock[rule]={(z.buy-s,z.sell-s) for z in trades}
                assert len(sale_clock[rule])==len(trades)
        results[rule]=by_case
        probe={}
        for i in range(s-1,e-2):
            a=signals[i].entry[rule]
            if a is None:continue
            buy=i+2
            assert s+1<=buy<e
            def ratio(name):
                series=books[name]
                sale=series[buy+1].o if buy+1<e else series[buy].c
                return F(sale,series[buy].o)
            selected=ratio(a)
            mean=sum(ratio(name) for name in assets)/7
            probe[buy-s]=(a,selected,mean)
        probes[rule]=probe
    return results,paths,probes,sale_clock

def main():
    assert blocks([5]*N,60,1,200)==[5*N,5*N]
    assert blocks([5]*N,7,1,200)==[5*N,5*N]
    one=load()[0]
    broad,d1,p1,c1=panel(one,SYMS)
    del one
    two=build()[0]
    eco,d2,p2,c2=panel(two,ASSETS)
    del two
    comparisons={}
    for i,r in enumerate(RULES):
        differential=[x-y for x,y in zip(d1[r],d2[r])]
        common=sorted(set(p1[r])&set(p2[r]))
        union=set(p1[r])|set(p2[r])
        both=len(common)
        summary={
            "net_diff_micro":sum(differential),
            "paired_9875_range_micro":{width:blocks(differential,width,i) for width in (7,30,60)},
            "same_entry_and_exit_count":len(c1[r]&c2[r]),
            "coincident_signal_hours":both,
            "union_signal_hours":len(union),
            "same_pick_count":sum(p1[r][h][0]==p2[r][h][0] for h in common),
            "trigger_jaccard":round(both/len(union),6) if union else None,
            "hour_broad":summarize_probe(list(p1[r].values())),
            "hour_ecosystem":summarize_probe(list(p2[r].values())),
            "coincident_hour_broad":summarize_probe([p1[r][h] for h in common]),
            "coincident_hour_ecosystem":summarize_probe([p2[r][h] for h in common])
        }
        comparisons[r]=summary
        print(r,broad[r]["primary"]["net"],eco[r]["primary"]["net"],summary["paired_9875_range_micro"],
              both,len(union),summary["hour_broad"]["rank_excess_bp"],summary["hour_ecosystem"]["rank_excess_bp"])
    doc={"method":sha256((HERE/"Common-window.md").read_bytes()).hexdigest(),
         "window_utc":["2025-02-01","2026-08-01"],"days":N,
         "units":"USD in millionths except basis-point diagnostics, raw counts and ratios",
         "broad":broad,"ecosystem":eco,"contrasts":comparisons}
    (HERE/"common.json").write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
if __name__=="__main__":main()
