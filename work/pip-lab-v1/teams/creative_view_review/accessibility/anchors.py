"""Freeze expected accessibility probes for the two three-place windows, offline."""
import csv
import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

here = Path(__file__).resolve().parent
src = here.parents[2] / "three_places"
hashes = json.loads((src / "Computed.json").read_bytes())
names = ["Daily.csv", "Accounts.json", "Sales.csv"]
for name in names:
    assert hashlib.sha256((src / name).read_bytes()).hexdigest() == hashes[name]
accounts = json.loads((src / "Accounts.json").read_bytes())
def key(row):
    return "/".join(row[k] for k in ("window","cost","mode"))
def rows(name):
    with (src / name).open(encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            if not row["excluded"]:
                yield row
days, sales = defaultdict(list), defaultdict(list)
for row in rows("Daily.csv"):
    days[key(row)].append(row)
for row in rows("Sales.csv"):
    sales[key(row)].append(row)
calendar = {"early":("2020-01-01","2023-12-31"),"later":("2024-01-01","2026-11-30")}
out = {"amounts":"integer microdollars","inputs":{k:hashes[k] for k in names},"series":{}}
for a in accounts:
    if a["excluded"]:
        continue
    k=key(a)
    trail=days[k]
    closed=sales[k]
    first,last=map(date.fromisoformat,calendar[a["window"]])
    assert len(trail)==(last-first).days+1
    assert all(row["date"]==(first+timedelta(days=i)).isoformat() for i,row in enumerate(trail))
    # January 1, 2024 was a Monday. The first close can already include positions.
    if a["window"]=="early" or a["mode"]=="Cash":
        assert int(trail[0]["equity"])==8_000_000
    else:
        assert int(trail[0]["positions"])>0 and int(trail[0]["equity"])!=8_000_000
    assert int(trail[-1]["equity"])==a["final"]==int(trail[-1]["cash"])
    assert sum(int(row["net"]) for row in closed)==a["final"]-8_000_000
    assert len(closed)==a["sales"]
    high=max(range(len(trail)),key=lambda i:int(trail[i]["equity"]))
    first_lot=next((i for i,row in enumerate(trail) if int(row["positions"])),None)
    last_move=max((i for i in range(1,len(trail)) if trail[i]["equity"]!=trail[i-1]["equity"]),default=0)
    probes={"Home":0,"ArrowRight":1,"first_open_lot":first_lot,"highest_daily_close":high,
            "last_change":last_move,"penultimate":len(trail)-2,"End":len(trail)-1}
    def point(i):
        if i is None:
            return None
        row=trail[i]
        return {"index":i,"date":row["date"],**{k:int(row[k]) for k in ("positions","cash","settled","equity")}}
    out["series"][k]={"days":len(trail),"sales":len(closed),"rejections":a["rejected"],
        "final":a["final"],"net":a["final"]-8_000_000,"ending_flat_days":len(trail)-1-last_move,
        "points":{name:point(i) for name,i in probes.items()}}
assert len(out["series"])==24
assert set(out["series"])=={f"{w}/{f}/{m}" for w in calendar for f in ("standard","stress") for m in ("Keep","Replace","Reset","Hold","BTC","Cash")}
assert out["series"]["early/stress/Reset"]["net"]==-4882
assert sum(r["days"] for r in out["series"].values())==30312
with (here/"Anchors.json").open("x",encoding="utf-8") as file:
    json.dump(out,file,indent=2)
    file.write("\n")
for k in ("early/stress/Reset","later/standard/Keep","later/stress/Keep","later/standard/Replace"):
    s=out["series"][k]
    print(k,s["final"],s["sales"],s["rejections"],s["points"]["last_change"]["date"],s["ending_flat_days"])

