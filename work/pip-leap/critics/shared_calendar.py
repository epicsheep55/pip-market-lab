"""Attribution of previously saved primary paths. Read-only, exactly four inputs."""
from pathlib import Path
from datetime import date, timedelta
from statistics import mean
from collections import Counter
import json, csv, hashlib, io

HERE=Path(__file__).resolve().parent
folder=HERE.parent/"director"/"validation"
digests={}
def load(name):
    assert name in ("computed.json","primary.csv","transfer.json","transfer-primary.csv")
    p=folder/name
    assert p.resolve()==p
    b=p.read_bytes()
    digests[name]=hashlib.sha256(b).hexdigest()
    return b.decode("utf-8-sig")

source={"original":json.loads(load("computed.json")),"transfer":json.loads(load("transfer.json"))}
first=date(2025,2,1)
last=date(2026,8,1)
n=(last-first).days
assert n==546
# Anchor the original index in its first monthly archive. Infer the relative offset
# independently via uniquely matching SOL gross per-unit outcomes of equal duration.
origin=date.fromisoformat(min(k[-7:] for k in source["original"]["archive_hashes"])+"-01")
assert origin==date(2024,7,1)
asset_sets={"original":sorted(set(k.split("USDT-1h-")[0] for k in source["original"]["archive_hashes"])),
          "transfer":sorted(source["transfer"]["asset_order"])}
assert set(asset_sets["original"])&set(asset_sets["transfer"])=={"SOL"}
def read(name):
    return [{k:v if k in ("symbol","rule","reason","exit_decision") else int(v) for k,v in r.items()}
            for r in csv.DictReader(io.StringIO(load(name)))]
led={"original":read("primary.csv"),"transfer":read("transfer-primary.csv")}
def duration(x):return x["sell"]-x["buy"]
offsets=Counter()
for a in led["original"]:
    if a["symbol"]!="SOL":continue
    for b in led["transfer"]:
        if b["symbol"]!="SOL" or duration(a)!=duration(b):continue
        if abs(a["gross"]/a["principal"]-b["gross"]/b["principal"])<4e-6:
            offsets[a["buy"]-b["buy"]]+=1
assert offsets=={4416:8}
lower={"original":(first-origin).days*24,"transfer":(first-origin).days*24-offsets.most_common(1)[0][0]}
rules=sorted(source["original"]["daily_marks"])
N=n*24
def total(g,k):return sum(r[k] for r in g)
def stat(g):
    return dict(count=len(g),net=total(g,"net"),market=total(g,"market"),excess=total(g,"net")-total(g,"market"),gross=total(g,"gross"),
                exposure_hours=sum(duration(r) for r in g),principal=total(g,"principal"),wins=sum(r["net"]>0 for r in g))

def profile(name):
    out={}
    for rule in rules:
        g=[r for r in led[name] if r["rule"]==rule]
        record=next(x for x in source[name]["results"] if x["case"]=="primary" and x["rule"]==rule)
        assert all(record[k]==stat(g)[k] for k in ("count","net","market","gross","exposure_hours","wins"))
        for r in g:
            r["start"]=r["buy"]-lower[name]
            r["end"]=r["sell"]-lower[name]
        z=[r for r in g if 0<=r["start"]<r["end"]<N]
        attrs=dict(full_original_path=stat(g),common=stat(z),sell_dated=stat([x for x in g if 0<=x["end"]<N]),
                   entry_dated=stat([x for x in g if 0<=x["start"]<N]),
                   boundary=[{k:x[k] for k in ("symbol","start","end","net","market")} for x in g
                             if x["start"]<0<=x["end"] or x["start"]<N<=x["end"]])
        if name=="original":
            marks=source[name]["daily_marks"][rule]
            attrs["pre_common_mark"]=marks[-n-1]
            attrs["mark_delta"]=marks[-1]-marks[-n-1]
        if rule=="C02":
            assert stat(z)==attrs["sell_dated"]==attrs["entry_dated"]
            def exclude(s):return stat([x for x in z if x["symbol"] not in s])
            t=(date(2025,9,26)-first).days
            attrs.update(by_symbol={k:stat([x for x in z if x["symbol"]==k]) for k in asset_sets[name]},
                         without_ZEC=exclude(["ZEC"]),without_ZEC_XRP=exclude(["ZEC","XRP"]),without_ORCA=exclude(["ORCA"]),
                         excise_90d_sells=stat([x for x in z if not t<=x["end"]//24<t+90]),
                         equal_halves=[stat([x for x in z if (x["end"]//24)//273==j]) for j in (0,1)],
                         cost_sensitive_below_cap=sum(x["principal"]<820000 for x in z),
                         minimum_size=min(x["principal"] for x in z),
                         pooled_bp={k:10000*total(z,k)/total(z,"principal") for k in ("net","market","gross")},
                         mean_leg_bp={k:10000*mean(x[k]/x["principal"] for x in z) for k in ("net","market","gross")})
        out[rule]=attrs
    return out
profiles={k:profile(k) for k in led}
def intervals(name):
    g=[x for x in led[name] if x["rule"]=="C02" and 0<=x["start"]<x["end"]<N]
    return {(x["start"],x["end"]) for x in g}
a,b=map(intervals,led)
def hours(z):
    return {k for i,j in z for k in range(i,j)}
def gap(key):
    p,q=[profiles[x]["C02"][key] for x in led]
    return {k:p[k]-q[k] for k in ("net","market","excess","gross")}
out=dict(input_sha256=digests,units="USD millionths except labeled fields and counts",method="Recorded entries and exits both inside [2025-02-01, 2026-08-01) UTC, no re-ranking, new orders or reset.",
         names=asset_sets,index_lower=lower,index_upper_exclusive={k:v+N for k,v in lower.items()},
         corroborating_SOL_gross_matches=dict(offsets),profiles=profiles,
         gap_original_less_transfer={k:gap(k) for k in ("common","full_original_path")},
         c02_overlap=dict(same_window_hours_from_start=sorted(a&b),
                         common_entry_days=len({x//24 for x,y in a}&{x//24 for x,y in b}),
                         overlapping_exposure_hours=len(hours(a)&hours(b))))
assert len(a&b)==1 and len(hours(a)&hours(b))==84
assert gap("common")=={"net":2198659,"market":384304,"excess":1814355,"gross":2213195}
print(json.dumps(out,indent=2,sort_keys=True,allow_nan=False))
