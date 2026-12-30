"""Offline metamorphic checks using only synthetic article metadata."""
from pathlib import Path
from runpy import run_path
from itertools import permutations
from datetime import UTC,datetime,timedelta

ROOT=Path(__file__).resolve().parent
END=datetime(2026,12,30,17,0,tzinfo=UTC)
TRACKED={"AAPL","MSFT"}
BASE=(41,-10,-10,"benzinga",("AAPL",))
CASES={
 "exact_repeat":[BASE,BASE],
 "reordered_tags":[(41,-10,-10,"benzinga",("AAPL","MSFT")),(41,-10,-10,"benzinga",("MSFT","AAPL"))],
 "conflicting_creation":[BASE,(41,-86401,-1,"benzinga",("MSFT",))],
 "conflicting_publisher":[BASE,(41,-10,-1,"unknown",("MSFT",))],
 "conflicting_revision":[BASE,(41,-10,-10,"benzinga",("MSFT",))],
 "future_revision":[BASE,(41,-10,1,"benzinga",("MSFT",))],
 "time_order":[BASE,(41,-10,-11,"benzinga",("MSFT",))],
 "changed_tags":[BASE,(41,-10,-5,"benzinga",("AAPL","MSFT")),(41,-10,-1,"benzinga",("MSFT",))],
 "lost_tags":[BASE,(41,-10,-1,"benzinga",("OTHER",))],
 "old_story_recent_update":[(41,-86401,-1,"benzinga",("AAPL",))],
 "inclusive_edge":[(41,-86400,-1,"benzinga",("AAPL",))],
 "independent_events":[BASE,(42,-1,-1,"benzinga",("MSFT",))]
}

def stamp(seconds):
    return (END+timedelta(seconds=seconds)).isoformat().replace("+00:00","Z")

def expected(records):
    n=a=m=0
    for key in {r[0] for r in records}:
        rows=[x for x in records if x[0]==key]
        if len({x[1] for x in rows})!=1 or any(
                src!="benzinga" or not -86400<=created<=updated<=0 for _,created,updated,src,_ in rows):
            continue
        versions={(x[2],frozenset(x[4])) for x in rows}
        if len({x[0] for x in versions})!=len(versions):
            continue
        names=max(versions,key=lambda x:x[0])[1]&TRACKED
        n+=bool(names)
        a+="AAPL" in names
        m+="MSFT" in names
    return (n,a,m)

def query(mod,rows):
    events=[dict(id=i,created_at=stamp(c),updated_at=stamp(u),source=s,symbols=list(t)) for i,c,u,s,t in rows]
    obj=mod["parse_news"](dict(news=events),int(END.timestamp())*10**9)
    return obj["within_24h"],obj["mentions"]["AAPL"],obj["mentions"]["MSFT"]

def compare(mod):
    report={}
    for name,group in CASES.items():
        variants=sorted(set(permutations(group)))
        rule={expected(v) for v in variants}
        if len(rule)!=1:
            raise AssertionError("control is order dependent")
        results={query(mod,v) for v in variants}
        report[name]=dict(orders_checked=len(variants),outcomes=len(results),invariant=len(results)==1,
                          agrees=results==rule)
    return report

def check():
    loader=run_path(str(ROOT/"news.py"))
    adapter=loader["load"](ROOT/"First.txt",loader["ORIGINAL"])
    report=compare(adapter)
    dependent=sorted(k for k,v in report.items() if not v["invariant"])
    disagreements=sorted(k for k,v in report.items() if not v["agrees"])
    if dependent!=["changed_tags","conflicting_creation","conflicting_publisher","conflicting_revision"]:
        raise AssertionError(dependent)
    if disagreements!=sorted(dependent+["future_revision","lost_tags","time_order"]):
        raise AssertionError(disagreements)
    return dict(groups=len(report),permutations=sum(v["orders_checked"] for v in report.values()),
                order_dependent=dependent,rule_disagreements=disagreements)

if __name__=="__main__":
    print(check())
