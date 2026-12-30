"""Reproduce the displayed findings from the six sealed anonymous files."""
from collections import Counter
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
STUDY=ROOT/"operator/study"


def load(path,digest):
    raw=path.read_bytes()
    if sha256(raw).hexdigest()!=digest:
        raise ValueError("changed source "+path.name)
    return json.loads(raw)


def facts():
    seals=load(STUDY/"Seals.json","c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8")
    data={k:load(STUDY/"one"/k,v) for k,v in seals.items()}
    obs,detail,plan=(data[x+".json"] for x in ("Observations","Detail","Research"))
    report=load(ROOT/"evidence50/closed/Reviewed.json","b10e511342043274b8a75dea1d08084f94f5b2880621bda1c5e5e4a77a084062")
    assert report["sha256"]==seals["Observations.json"] and not report["unresolved_positions"]
    assert not report["breaches"] and not report["market_reviewed"] and not report["application_evidence"]
    assert report["market"]==[1,4] and report["fresh_sales"]==[0,100] and not report["live_authority"]
    assert report["credit_added"]==report["verified_trades"]==0
    profile=plan["profile"]
    assert profile["reference_only"] and profile["cash"]==profile["equity"]==10 and not profile["connected"]
    assert plan["scheduled"]==list("ABBABAABABBA")
    prev="Research.json"
    for n in (1,2,3):
        name=f"Round{n}.json"
        assert data[name]["previous"]==seals[prev] and data[name]["cycles"]==obs["cycles"][4*n-4:4*n]
        prev=name
    assert detail["terminal"]==seals[prev] and len(detail["screens"])==len(obs["cycles"])==12
    assert all(s["position"]==i and s["health"]["state"]=="partial" and s["health"]["selected"]==3
               for i,s in enumerate(detail["screens"],1))
    stamps=[obs["cycles"][0]["screen_us"],obs["cycles"][-1]["review_us"]]
    assert [datetime.fromtimestamp(t//1000000,timezone.utc).isoformat() for t in stamps]==[
        "2026-12-30T14:35:46+00:00","2026-12-30T14:41:17+00:00"]
    seen=set()
    groups=Counter()
    reason=Counter()
    disposition=Counter()
    assigned=[]
    for i,(cycle,arm) in enumerate(zip(obs["cycles"],plan["scheduled"],strict=True),1):
        assert cycle["position"]==i and len(cycle["rows"])==3
        for row in cycle["rows"]:
            assert row["selected"] and not row["started"]
            attempt=row["attempt"]
            if row["coin"] in seen:
                assert attempt is None
                disposition["repeat"]+=1
                continue
            seen.add(row["coin"])
            if not row["preflight"]:
                assert row["preflight"] is False and attempt is None
                disposition["blocked"]+=1
                continue
            assert attempt["event"]=="entry_refused" and attempt["amount"]==row["amount"]
            assert (attempt["method"],attempt["bps"])=={"A":("order",74),"B":("build",75)}[arm]
            groups[(i+3)//4,arm,row["amount"]]+=1
            reason[attempt["reason"]]+=1
            assigned.append((i,row["slot"],attempt["reason"]))
    assert disposition==dict(repeat=28,blocked=3) and len(seen)==8
    assert Counter(d["reason"] for d in detail["diagnostics"])==dict(repeat=28,assigned=5,safety_refused=3)
    assert Counter(r["kind"] for r in detail["requests"])==dict(entry=5,price=4)
    assert groups=={(1,"A",500000):1,(1,"A",750000):2,(2,"A",750000):1,(3,"B",500000):1}
    assert reason==dict(entry_route_refused=1,entry_wrong_pool=1,entry_response=1,entry_impact=2)
    assert sorted(assigned)==sorted((d["position"],d["slot"],d["first_code"]) for r in report["rounds"]
        for g in r["groups"] for d in g["decisions"] if d["reason"]=="entry_refused" and d["gross_ratio"] is None)
    assert [(i,j) for i,j,_ in assigned]==[(r["position"],r["slot"]) for r in detail["requests"] if r["kind"]=="entry"]
    assert sum(groups.values())==report["assigned"]==5
    for rnd in report["rounds"]:
        for cell in rnd["groups"]:
            n=groups[rnd["round"],cell["arm"],cell["amount"]]
            assert cell["availability"]==([0,n] if n else None) and cell["counts"]["failure"]==n
    return groups


if __name__=="__main__":
    print(facts())
