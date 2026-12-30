"""Reconcile PIP-47 chronology against memberships. No strategy or price logic."""
from collections import Counter,defaultdict
from datetime import datetime
from seal import H,check,rows
from hours import FOCUS,VALID,iso

KEY=("group","window","rule","scenario","omitted")
def key(r):return tuple(r[k] for k in KEY)
def kdict(r):return {k:r[k] for k in KEY}


def bins(k):
    group,window,rule,cost,omit=k
    yield "all_repetitions"
    if window=="full":yield "continuous_all"
    if cost=="standard" and not omit:
        yield "standard_non_omitted"
        yield "standard_"+window.split("-")[0]
        yield "standard_"+window.split("-")[0]+"_"+rule


def stats(items):
    tally=Counter()
    gaps=set()
    held=set()
    sales=set()
    stamps=set()
    runs=set()
    for e in items:
        kind=e[0]
        if kind=="case":
            _,count,miss=e
            tally["cases"]+=1
            tally["saved_sale_count"]+=count
            tally["missed_entry_attempts"]+=miss
        elif kind=="closed":
            _,s,a,b=e
            sales.add((s,a,b))
            tally["priced_sale_rows"]+=1
        else:
            _,s,a,b,due,g0,g1,tag=e
            gaps.add((s,b))
            held.add((s,a,b))
            stamps.add(b)
            runs.add((g0,g1))
            tally["blocked_rows"]+=1
            tally["blocked_during_hold" if due>b else "blocked_at_exit"]+=1
            tally["expiry_inside_same_hole"]+=int(g0<=due<g1)
            tally["class_"+tag]+=1
    check(tally["saved_sale_count"]==tally["priced_sale_rows"],"sale totals")
    return dict(cases=tally["cases"],priced_sale_rows=tally["priced_sale_rows"],distinct_sales=len(sales),
                missed_entry_attempts=tally["missed_entry_attempts"],blocked_rows=tally["blocked_rows"],
                blocked_during_hold=tally["blocked_during_hold"],blocked_at_exit=tally["blocked_at_exit"],
                scheduled_expiry_inside_same_hole=tally["expiry_inside_same_hole"],distinct_gap_hours=len(stamps),
                distinct_symbol_gap_hours=len(gaps),distinct_positions=len(held),distinct_hole_intervals=len(runs),
                common=tally["class_common"],isolated=tally["class_isolated"],shared=tally["class_shared"],thin=tally["class_thin"])


def interval(x,s,i):
    check(not x.valid(s,i),"expected hole")
    lo=hi=i
    while lo>0 and not x.valid(s,lo-1):lo-=1
    while hi<x.n and not x.valid(s,hi):hi+=1
    return lo,hi


def focus(x,tables):
    s,requested=FOCUS[x.group]
    t=x.slot(int(datetime.fromisoformat(requested).timestamp()))
    lo,hi=interval(x,s,t)
    check(lo>0 and hi<x.n and lo==t,"gap boundaries")
    watched=[]
    for i in range(lo-1,hi+1):
        tag,active,bad=x.detect(i)
        for sym in x.symbols:
            n=x.trades[sym][i]
            tables["focus"].add(group=x.group,focus_symbol=s,utc=x.utc(i),symbol=sym,location="before" if i<lo else "after" if i==hi else "hole",
              support=int(sym in active),state=x.label(sym,i),exact_open_trades=n if n>=0 else None,
              intersecting_intervals=x.raw[sym][i],classification=tag)
        if lo<=i<hi:
            watched.append(dict(utc=x.utc(i),support=active,missing=bad,classification=tag,
                          no_intersecting_raw=tuple(sym for sym in active if not x.raw[sym][i]),
                          target_reason=x.label(s,i),not_supported={sym:x.label(sym,i) for sym in x.symbols if sym not in active}))
    return dict(symbol=s,first_gap=x.utc(lo),end_exclusive=x.utc(hi),hours=hi-lo,before=x.utc(lo-1),after=x.utc(hi),
                preceding_trade_count=x.trades[s][lo-1],subsequent_trade_count=x.trades[s][hi],observations=watched)


def assess(x,tables):
    group=x.group
    records=defaultdict(list)
    counts={}
    blocked={}
    gaps=Counter()
    requested=FOCUS[group]
    hard={}
    for r in rows(H/"cases.csv"):
        if r["group"]!=group:continue
        k=key(r)
        check(k not in counts,"duplicate case")
        counts[k]=int(r["sales"])
        for category in bins(k):records[category].append(("case",counts[k],int(r["missed_entry"])))
        if not r["unpriced_at"]:continue
        check(not r["net"] and r["status"] in ("missing_exit","missing_held"),"unresolved case")
        sym=r["open_symbol"]
        i=x.slot(int(r["open_entry"]))
        t=x.slot(int(r["unpriced_at"]))
        due=i+96*(int(r["open_extensions"])+1)
        check(i<t<=due<x.n and x.state[sym].count(b"A",i,t)==t-i and not x.valid(sym,t),"unpriced stop")
        check((r["status"]=="missing_exit")== (due==t),"exit label")
        lo,hi=interval(x,sym,t)
        tag,members,bad=x.detect(t)
        check(t==lo and sym in bad,"gap prior context")
        for cat in bins(k):records[cat].append(("gap",sym,i,t,due,lo,hi,tag))
        blocked[k]=(r["status"],sym,x.utc(i),x.utc(t))
        gaps[sym,t]+=1
        at_expiry=lo<=due<hi
        tables["blocked"].add(**kdict(r),symbol=sym,entry_utc=x.utc(i),gap_utc=x.utc(t),status=r["status"],effective_renewals=r["open_extensions"],
               due_utc=x.utc(due),hours_to_due=due-t,missing_until_exclusive=x.utc(hi),hours_missing=hi-lo,
               due_inside_gap=int(at_expiry),reason=x.label(sym,t),supported=len(members),missing=len(bad),classification=tag,
               none_intersect=int(all(not x.raw[j][t] for j in members)))
        if k[1]=="full" and k[3]=="standard" and not k[4]:
            check((sym,x.utc(t))==requested,"headline gap")
            hard[k[2]]=dict(sales=counts[k],entry=x.utc(i),first_gap=x.utc(t),due=x.utc(due),
                            gap_includes_due=at_expiry,remaining_hours_to_due=due-t)
    ref={key(r):(r["status"],r["open_symbol"],r["open_utc"],r["unpriced_utc"]) for r in rows(H/"gaps.csv") if r["group"]==group}
    check(ref==blocked and set(hard)=={"renew","fixed"},"gap reference")
    for r in rows(H/"trades.csv"):
        if r["group"]!=group:continue
        k=key(r)
        sym=r["symbol"]
        a=x.slot(int(r["entry"]))
        b=x.slot(int(r["exit"]))
        check(0<=a<=b<x.n and x.state[sym].count(b"A",a,b+1)==b-a+1,"sale over missing bar",k)
        counts[k]-=1
        for cat in bins(k):records[cat].append(("closed",sym,a,b))
    check(all(v==0 for v in counts.values()),"sale coverage")
    summary={}
    for title,events in sorted(records.items()):
        report=stats(events)
        tables["impact"].add(group=group,scope=title,**report)
        summary[title]=report
    hold={}
    for r in rows(H/"passive.csv"):
        if r["group"]!=group or r["window"]!="full" or r["scenario"]!="standard":continue
        a,b=(x.slot(int(r[k])) for k in ("entry","exit"))
        sym=r["symbol"]
        holes=[i for i in range(a,b+1) if not x.valid(sym,i)]
        check(len(holes)==int(r["missing_hours"]) and (x.utc(holes[0]) if holes else "")==r["gap_utc"],"passive gaps")
        check(bool(holes)==(r["net"]==""),"passive gap outcome")
        hold[r["reference"]]=dict(symbol=sym,entry=x.utc(a),exit=x.utc(b),missing_hours=len(holes),first_gap=r["gap_utc"],
                                   classes=dict(Counter(x.tags[i] for i in holes)))
    check(set(hold)=={"btc","first"},"passive references")
    for (sym,i),m in sorted(gaps.items(),key=lambda item:(item[0][1],item[0][0])):
        a,b=interval(x,sym,i)
        tables["blocked_by_hour"].add(group=group,symbol=sym,hour_utc=x.utc(i),end_exclusive=x.utc(b),
                                    hours=b-a,unresolved_scenarios=m,classification=x.tags[i],reason=x.label(sym,i))
    return dict(focus=focus(x,tables),paths=hard,passive=hold,summary=summary)
