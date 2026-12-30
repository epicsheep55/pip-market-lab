"""Coverage counts independent of scanner and quote health."""
from collections import Counter
from math import isfinite
from acceptance import FIRST, check, load, digest

def number(x):
    return type(x) is int and x>=0

def classify(c):
    n,a,b = c["candidates"],c["reports"],c["omissions"]
    check(number(n) and n<=6,"candidate count")
    check(type(c["risk_outage"]) is bool,"unknown outage")
    if a is None or b is None:
        check(a is None and b is None,"split observation")
        return "unknown"
    check(number(a) and number(b) and a+b==n,"coverage")
    return "empty" if n==0 else "none" if a==0 else "partial" if b else "complete"

def combine(rows):
    counts=Counter()
    grouped={k:[] for k in ("complete","partial","none","unknown","empty")}
    flags,without,full_outage,post_gap=[],[],[],[]
    after=False
    last=0
    for expected,row in enumerate(rows,FIRST):
        i,t=row["cycle"],row["at"]
        check(type(i) is int and i==expected,"order or missing receipt")
        check(type(t) in (float,int) and isfinite(t) and t>last,"publication order")
        last=t
        c=row["counts"]
        state=classify(c)
        grouped[state].append(i)
        counts["candidates"]+=c["candidates"]
        if state=="unknown":
            counts["unresolved"]+=c["candidates"]
        else:
            counts["reports"]+=c["reports"]
            counts["omissions"]+=c["omissions"]
        if c["risk_outage"]:
            flags.append(i)
            if state=="complete":
                full_outage.append(i)
        if state in ("partial","none"):
            after=True
            if not c["risk_outage"]:
                without.append(i)
        elif after and state=="complete":
            post_gap.append(i)
            after=False
        for src,keys in [(c,("requested","complete")),(row,("skipped","failed")),
                         (row["row_counts"],("approved","entered"))]:
            for k in keys:
                check(number(src[k]),k)
                counts[k]+=src[k]
        counts["technical_passes"]+=int(row["technical_pass"] is True)
    check(counts["candidates"]==counts["reports"]+counts["omissions"]+counts["unresolved"],"total")
    counts["unresolved"]+=0
    return dict(coverage=grouped,scans=len(rows),totals=dict(counts),
        risk_outage=flags,full_reports_with_outage=full_outage,
        omissions_without_outage=without,first_complete_after_gap=post_gap)

def packet(size):
    check(size in (1,12),"only predeclared windows")
    names=[f"screens/{i}.json" for i in range(FIRST,FIRST+size)]
    rows=[load(name) for name in names]
    return {"scans":combine(rows),"hashes":{name:digest(name) for name in names}}

def challenge():
    def make(n,a,b,r):
        return dict(candidates=n,reports=a,omissions=b,risk_outage=r)
    for values, expected in [((3,3,0,True),"complete"),((3,2,1,False),"partial"),
                             ((3,0,3,True),"none"),((2,None,None,False),"unknown"),
                             ((0,0,0,False),"empty")]:
        check(classify(make(*values))==expected,"collapsed distinct conditions")
    for bad in [(3,3,1,False),(3,2,None,False),(3,True,2,True),(2,2,0,0),(2,-1,3,True)]:
        try:
            classify(make(*bad))
        except ValueError:
            continue
        raise AssertionError("bad counts accepted")
    return {"distinct_states":5,"corrupt_refusals":5}
