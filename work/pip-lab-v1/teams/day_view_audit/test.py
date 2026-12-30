"""Synthetic PIP-71 reports in memory. No application, event source or public observations."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import json
import sys

C = SimpleNamespace(**run_path(str(Path(__file__).resolve().with_name("check.py"))))
ROLES = set(("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN "
             "TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF").split())
OPTIONAL = set("WHALE_TRACKER VOLUME_ANALYST X_SENTIMENT TG_SCANNER".split())
REQUIRED = ROLES - OPTIONAL
GATE = "MACRO_CHIEF"
GATE_NO = {GATE, "X_SENTIMENT"}
WAITS = ("DEV_WATCHER", "TG_SCANNER", "X_SENTIMENT")


def sum_dicts(items):
    # Fixture arithmetic deliberately separate from each independent validator.
    if not items:
        return {}
    if type(items[0]) is int:
        return sum(items)
    if set(items[0]) == {"count","seconds","minimum","maximum"}:
        filled = [x for x in items if x["count"]]
        return dict(count=sum(x["count"] for x in items), seconds=sum(x["seconds"] for x in items),
                    minimum=min((x["minimum"] for x in filled), default=None),
                    maximum=max((x["maximum"] for x in filled), default=None))
    fields = set().union(*(d.keys() for d in items))
    return {k:sum_dicts([x[k] for x in items if k in x]) for k in fields}


def votes(rows):
    n = len(rows)
    histogram = [sum(len(r)==i for r in rows) for i in range(13)]
    actual = sum(REQUIRED<=r and len(r)>=10 for r in rows)
    return dict(rows=n, pools=n, cycles=n, history_consistent=n, histogram=histogram,
                best=max(map(len, rows),default=None), best_full=max((len(r) for r in rows if REQUIRED<=r),default=None),
                actual_pattern=actual, stored_approvals=sum(len(r)==12 for r in rows),
                timing_ceiling=actual, new_ceiling=0, negative={r:sum(r not in s for s in rows) for r in ROLES},
                waiting={r:0 for r in WAITS}, waiting_all=0, smart_and_volume=sum({"WHALE_TRACKER","VOLUME_ANALYST"}<=s for s in rows),
                both_veto_yes=sum({GATE,"RUG_GUARD"}<=s for s in rows), three_prices=0, paired_intervals=0,
                three_audits=0,times_present=0)


def count_gate(rows):
    n=len(rows)
    out = dict(rows=n,pools=n,cycles=n,repeat_reviews=0,repeated_pools=0)
    if n:
        yes = sum(GATE in s for s in rows)
        out.update(first_pool=n,first_20m=n,gate_yes=yes,gate_no=n-yes,rug_yes=n,rug_no=0,
                   other_required_yes=n,seven_plus=n,ten_plus=sum(len(s)>=10 for s in rows),
                   stored_approvals=sum(len(s)==12 for s in rows),route_no_0=n,
                   route_any_no=0,route_same_all_three=0,route_same_any=0,holder_no=0,migration_no=0,
                   size_no=0,liquidity_no=0,sniper_no=0,exit_no=0)
    return out


def gates(rows):
    yes = [r for r in rows if GATE in r]
    no = [r for r in rows if GATE not in r]
    groups = {"positive":yes, "price_band":no}
    return dict(totals=count_gate(rows), gate_no=count_gate(no),
                by_cause={k:count_gate(x) for k,x in groups.items() if x},
                quote_state={"verified_full":len(rows)} if rows else {})


def decision(i,empty=False):
    # 12 YES approved, 10 YES vetoed, 8 mandatory YES below threshold.
    rows = [] if empty else [ROLES, ROLES-GATE_NO, REQUIRED]
    groups = dict(all=rows,seven=rows,mandatory_except_holder=[r for r in rows if GATE in r])
    start,end = C.DECISIONS[i]
    span = end-start
    gap = span if empty else span//4
    v = dict(start=start,end=end,largest_absence_seconds=gap,excluded={},
             **{name:votes(r) for name,r in groups.items()})
    gate = {name:gates(r) for name,r in dict(groups,rug_yes=rows,mandatory_except_gate=rows).items()}
    m = int(not empty)
    totals = dict(rows=3*m,histories=3*m,gate_yes=2*m,gate_no=m,both=2*m,ten=2*m,required=m,
                  approved=m,repeats=0,first_pool=3*m,first_20m=3*m,verified=3*m,
                  route_three_no=0,gate_three_no=0,gate_same_three=0,other_ten=m,other_required=m)
    window = dict(index=i,seconds=span,regular=False,gap=gap,best=12 if m else None,totals=totals,
                  causes={"positive":2,"price_band":1} if m else {},
                  histogram=v["all"]["histogram"],negative=v["all"]["negative"])
    return v,gate,window


def day_total(items,indices):
    indices = list(indices)
    docs = [items[i] for i in indices if items[i] is not None]
    return dict(periods=len(indices),missing=[i for i in indices if items[i] is None],recorded=len(docs),
                empty=sum(r["totals"]["rows"]==0 for r in docs),regular=0,
                observed_seconds=sum(w["seconds"] for w in docs),longest_bound=max((w["gap"] for w in docs),default=None),
                best=max((w["best"] for w in docs if w["best"] is not None),default=None),
                totals=sum_dicts([w["totals"] for w in docs]) if docs else None,
                causes=sum_dicts([w["causes"] for w in docs]),negative=sum_dicts([w["negative"] for w in docs]),
                windows=docs)


def times(values):
    return dict(count=len(values),seconds=sum(values),minimum=min(values,default=None),maximum=max(values,default=None))


def quote_period(i,empty=False):
    # Four overlapping first-hour anchors. Only usable follow-ups enter request clocks.
    count = 0 if empty else 4
    checked = {}
    for name, reasons, elapsed in (
        ("quarter", ("same_bound_covers","smaller_assumed_covers","larger","absent"), [840+i,1300,1800]),
        ("late", ("same_outside","smaller_bound_unproven","later_quote","absent"), [2692+i,3300]),
    ):
        if empty:
            elapsed = []
        checked[name] = dict(attempts=count, counts={k:1 for k in reasons} if count else {},
                             since_record=times(elapsed), since_request=times([v+12 for v in elapsed]))
    buckets = dict(range=3,within_62=2,within_42=1,large=1) if count else {}
    group = dict(anchors=count, approved=count, history=count, profiles=buckets, proposed=buckets,
                 negative={}, checks=checked)
    scan = dict(rows=10 if count else 0, first_hour=count, pools=count, history=10 if count else 0,
                approved=count,first_approved=count,grades={"usable":9,"no_full_quote":1} if count else {},
                excluded={},period_gap=1800+i if count else 7200)
    return dict(scan=scan,groups={k:deepcopy(group) for k in ("approved","quoted","risk")})


def profiles(setups, cases):
    out = {}
    for key in setups:
        both = key.endswith("both")
        par, fixed, names = Counter(),Counter(),Counter()
        for tier,recorded in cases:
            if tier == "unusable":
                p,f = "no_target","no_target"
            elif tier == "high":
                p,f = "changed_mark_ok","changed_mark_ok"
            elif both and tier in {"low","middle"}:
                p,f = "unchanged_stop","same_low_yes_no"
            else:
                p,f = "unchanged_mark_ok","same_ok_yes_yes"
                names[tier]+=1
            par[p]+=1
            if recorded=="bound":
                fixed[f]+=1
        out[key]=dict(parity=dict(par),fixed=dict(fixed),tickets_unchanged=dict(names))
    return out


def group(cases):
    codes = [str(w)+"_"+s for w in (165,170) for s in ("none","target","both")]
    cents = {"low":"c42","middle":"c62","high":"c82","other":"c70","unusable":"unusable"}
    return dict(anchors=len(cases), ticket=dict(Counter(k for k,r in cases)),
                cents=dict(Counter(cents[k] for k,r in cases)),
                availability=dict(Counter("bound" if r in ("tie","history") else r for k,r in cases)),
                recorded=dict(Counter(r for k,r in cases)), profiles=profiles(codes,cases))


def size_period(i,empty=False):
    direct = [] if empty else [("low","bound"),("middle","bound"),("high","bound"),("other","bound")]
    wrapped = [] if empty else [("other","unbound"),("unusable","bound"),("middle","history"),("low","tie")]
    all_cases = direct + wrapped
    n=len(all_cases)
    scan=dict(periods=1,rows=n+int(bool(n)),pools=n,approvals=n,gap_ceiling=990+i if n else 7200,exclusions={})
    return dict(scan=scan,groups={k:group(all_cases) for k in ("first","approved","risk","quoted")},
                quoted_by_asset=dict(direct=group(direct),wrapped=group(wrapped)))


def size_stats(result):
    if result is None:
        return {}
    def stats(g):
        d = Counter(g["recorded"])
        return dict(anchors=g["anchors"],priced=g["anchors"],bound=d["bound"],ties=d["tie"],history=d["history"])
    return dict(**{k:v for k,v in result["scan"].items() if k!="exclusions"},
                groups={k:stats(v) for k,v in result["groups"].items()})


def fixture(edition, mode="complete"):
    n,l,s = C.EDITIONS[edition]
    mem = {}
    def save(path, item):
        mem[path] = C.encode(item)
        return C.digest(mem[path])
    def missing(i):
        return mode=="missing" or (mode=="mixed" and i==2)
    def empty(i):
        return mode=="empty" or (mode=="mixed" and i==3)
    ids, series = [], []
    for i in range(n):
        if missing(i):
            ids.append(C.MISSING)
            series.append(None)
            continue
        v,g,w = decision(i,empty(i))
        series.append(w)
        if i<5:
            x=save(f"visits/window-{i}.json",dict(pin=C.VISITS,summary=v))
            y=save(f"gate/window-{i}.json",dict(index=i,source=x,method=C.GATE,collector=C.COLLECTOR,counts=g))
            ids.append(x+"/"+y)
        else:
            ids.append(save(f"day/reviews-{i:02}.json",dict(period=i,pin=C.DAY,visits=v,counts=g)))
    if mode=="mixed":
        save("visits/window-2.json",dict(pin=C.VISITS,summary=decision(2)[0]))
    subsets = dict(initial=range(1),underway=range(1,2),prior_followup=range(2,5),additional=range(5,n),complete=range(n))
    doc=dict(pin=C.DAY,ids=ids,through=C.EDGES[n],**{k:day_total(series,v) for k,v in subsets.items()})
    a=save(f"day/Summary-{n}.json",doc)
    save(f"day/Audited-{n}.json",dict(source=a,design=C.DAY,inputs=doc["complete"]["recorded"],
         check="independent counts matched",method=C.DAY_METHOD))
    pairs, buckets, links = [], [], []
    for i in range(l):
        if missing(i):
            links.append(C.MISSING)
            continue
        p=quote_period(i,empty(i))
        pairs.append(p)
        links.append(save(f"quote_lots/Pair-{i}.json",dict(index=i,pin=C.LOTS,start=C.PAIRS[i][0],end=C.PAIRS[i][1],outcome=p)))
    q=sum_dicts(pairs) if pairs else None
    if q:
        del q["scan"]["period_gap"]
        q["scan"]["max_period_gap"]=max(p["scan"]["period_gap"] for p in pairs)
    b=save(f"quote_lots/Total-{l}.json",dict(periods=l,recorded=len(pairs),ids=links,pin=C.LOTS,
           missing=[i for i in range(l) if missing(i)],available=q))
    links=[]
    for i in range(s):
        if missing(i):
            links.append(C.MISSING)
            continue
        val=size_period(i,empty(i))
        buckets.append(val)
        src=save(f"screen_size/Block-{i}.json",dict(index=i,pin=C.SIZE,start=C.BLOCKS[i][0],end=C.BLOCKS[i][1],result=val))
        links.append(src)
        save(f"screen_size/Audited-period-{i}.json",dict(method=C.SIZE,source=src,validator=C.SIZE_METHOD,counts=size_stats(val)))
    z=sum_dicts(buckets) if buckets else None
    if z:
        z["scan"]["gap_ceiling"]=max(x["scan"]["gap_ceiling"] for x in buckets)
    c=save(f"screen_size/Review-{s}.json",dict(periods=s,available=len(buckets),pin=C.SIZE,ids=links,summary=z))
    save(f"screen_size/Audited-summary-{s}.json",dict(method=C.SIZE,validator=C.SIZE_METHOD,source=c,counts=size_stats(z)))
    return mem,[a,b,c]


def altered(inputs, pins, name, path, value, relink=True):
    """When requested, propagate fresh hashes all the way up so a digest check cannot mask bad arithmetic."""
    files, hashes = inputs.copy(), pins.copy()
    item = C.decode(files[name])
    slot = item
    for key in path[:-1]:
        slot = slot[key]
    slot[path[-1]] = value
    changes = [(name, C.encode(item))]
    while changes:
        key, content = changes.pop()
        original = files[key]
        C.need(original != content, "ineffective mutation")
        files[key]=content
        if not relink:
            break
        old, new = C.digest(original), C.digest(content)
        hashes = [new if h==old else h for h in hashes]
        for child, data in list(files.items()):
            if old.encode() in data:
                changes.append((child, data.replace(old.encode(),new.encode())))
    return files, hashes


def run():
    C.need(sys.version_info[:2]==(3,12) and __debug__, "Python 3.12")
    checks=C.validators()
    accepted={}
    rejected=[]
    def refuse(label,call):
        try:
            call()
        except ValueError:
            rejected.append(label)
        else:
            raise ValueError("mutation passed " + label)
    for edition,(n,l,s) in C.EDITIONS.items():
        at=C.due_time(edition)
        expected_release = "2026-12-28T12:00:30Z" if n==5 else "2026-12-28T23:00:30Z"
        C.exact(C.utc(at),expected_release,"release floor")
        for mode in ("complete","mixed","empty","missing"):
            mem, pins = fixture(edition,mode)
            out=C.inspect(C.Sources(mem),checks,edition,pins,at)
            C.need(out["mode"]=="synthetic controls" and out["pass_checks"],"synthetic status")
            decision,lot,size=(out[k] for k in ("decisions","quote_lots","screen_size"))
            C.need(out["all_windows_available"]==(mode in ("complete","empty")), "coverage flag")
            for study,count,rows in ((decision,n,3),(lot,l,10),(size,s,9)):
                k=0 if mode in ("missing","empty") else count-2 if mode=="mixed" else count
                C.exact(study["rows"], None if mode=="missing" else k*rows, "available denominators")
                C.exact(study["empty"],list(range(count)) if mode=="empty" else [3] if mode=="mixed" else [],"empty periods")
                C.exact(study["missing"],list(range(count)) if mode=="missing" else [2] if mode=="mixed" else [],"missing periods")
                if mode=="missing":
                    C.need(study["max_within_period_gap"] is None and study["observed_seconds"]==0,"blank duration")
                elif mode=="mixed":
                    C.need(study["windows"][2]["gap"] is None and study["windows"][3]["rows"]==0,"empty versus missing")
            C.exact(decision["incomplete_pairs"],[2] if mode=="mixed" else [],"partial visit and gate pair")
            if mode in ("complete","mixed"):
                kd=n-2 if mode=="mixed" else n
                kl=l-2 if mode=="mixed" else l
                ks=s-2 if mode=="mixed" else s
                C.exact([decision["votes"][k] for k in ("ten_yes_any_roles","all_eight_yes","all_eight_and_ten","approvals")],
                        [kd*2,kd*2,kd,kd],"not every ten-vote decision qualifies")
                # Deliberate complete overlap. Each group contributes its own denominator.
                for group in lot["groups"].values():
                    C.exact(group["anchors"],4*kl,"overlap")
                    a,b=group["follow_up_15_30"],group["follow_up_45_55"]
                    C.exact([a["matched"],a["same"],a["smaller_unsold"],a["larger"],a["since_decision"]["count"],
                             b["matched"],b["full_in_budget"],b["smaller_unsold"],b["since_request"]["count"]],
                            [3*kl,kl,kl,kl,3*kl,2*kl,0,kl,2*kl],"matched timing and inventory")
                for group in size["groups"].values():
                    a=group["profiles"]["170_both"]
                    C.exact([group["anchors"],a["parity"]["unchanged_stop"],a["parity"]["changed"],
                             a["recorded"]["unchanged"],a["recorded"]["no_target"],a["recorded"]["also_clears_ceiling"]],
                            [8*ks,4*ks,ks,3*ks,ks,ks],"unusable versus changed versus evaluated")
            if mode=="empty":
                q=lot["groups"]["approved"]["follow_up_15_30"]["since_decision"]
                C.exact(q,dict(count=0,minimum=None,maximum=None,seconds=0),"empty timing")
            if mode=="missing":
                C.need(decision["votes"] is lot["groups"] is size["groups"] is None,"missing summary")
            accepted[edition+"/"+mode] = dict(release=expected_release, checked_files=len(out["sources"]),
                    rows_by_study=[decision["rows"],lot["rows"],size["rows"]],
                    observed_seconds_by_study=[decision["observed_seconds"],lot["observed_seconds"],size["observed_seconds"]])
        mem,pins=fixture(edition)
        refuse(edition+" too early",lambda:C.inspect(C.Sources(mem),checks,edition,pins,at-0.001))
        other="5+5+5" if n==14 else "14+10+10"
        refuse(edition+" wrong edition",lambda:C.inspect(C.Sources(mem),checks,other,pins,C.due_time(other)))
    edition="5+5+5"
    at=C.due_time(edition)
    mem,pins=fixture(edition)
    def test(f,h):
        return C.inspect(C.Sources(f),checks,edition,h,at)
    refuse("duplicate key", lambda:C.decode(b'{"n":1,"n":2}'))
    refuse("nonfinite value", lambda:C.decode(b'{"n":Infinity}'))
    refuse("reused summary digest",lambda:test(mem,[pins[1],pins[1],pins[2]]))
    refuse("swapped study digests",lambda:test(mem,[pins[1],pins[0],pins[2]]))
    refuse("bad summary hash",lambda:test(mem,["a"*64,*pins[1:]]))
    for key in sorted(mem):
        bad=dict(mem)
        del bad[key]
        refuse("omitted "+key,lambda:test(bad,pins))
    bad=dict(mem)
    bad["quote_lots/Pair-1.json"],bad["quote_lots/Pair-2.json"]=bad["quote_lots/Pair-2.json"],bad["quote_lots/Pair-1.json"]
    refuse("swapped windows",lambda:test(bad,pins))
    bad=dict(mem)
    bad["screen_size/Block-1.json"]+=b" "
    refuse("altered bytes",lambda:test(bad,pins))
    mutations=[
        ("day/Summary-5.json",["complete","totals","approved"],4),
        ("day/Summary-5.json",["initial","periods"],True),
        ("day/Summary-5.json",["underway","windows",0,"index"],0),
        ("day/Summary-5.json",["prior_followup","observed_seconds"],16201),
        ("day/Summary-5.json",["additional","longest_bound"],0),
        ("day/Summary-5.json",["through"],C.EDGES[5]+1),
        ("day/Summary-5.json",["ids",0],"missing"),
        ("day/Summary-5.json",["ids",0],C.decode(mem["day/Summary-5.json"])["ids"][1]),
        ("day/Audited-5.json",["method","arithmetic.py"],"0"*64),
        ("day/Audited-5.json",["check"],"unverified"),
        ("day/Audited-5.json",["inputs"],4),
        ("gate/window-0.json",["source"],"a"*64),
        ("gate/window-1.json",["collector"],"a"*64),
        ("gate/window-2.json",["counts","all","totals","gate_yes"],3),
        ("visits/window-0.json",["summary","all","actual_pattern"],2),
        ("visits/window-2.json",["summary","largest_absence_seconds"],10),
        ("quote_lots/Total-5.json",["available","scan","max_period_gap"],9000),
        ("quote_lots/Total-5.json",["missing"],[0]),
        ("quote_lots/Pair-1.json",["start"],C.BLOCKS[1][0]),
        ("quote_lots/Pair-1.json",["index"],2),
        ("quote_lots/Pair-1.json",["pin"],C.DAY),
        ("quote_lots/Pair-1.json",["outcome","groups","approved","checks","quarter","since_record","count"],4),
        ("quote_lots/Pair-1.json",["outcome","groups","approved","checks","late","since_request","minimum"],100),
        ("quote_lots/Pair-1.json",["outcome","groups","approved","checks","quarter","counts","larger"],2),
        ("screen_size/Audited-summary-5.json",["counts","groups","first","priced"],41),
        ("screen_size/Audited-period-0.json",["validator"],"b"*64),
        ("screen_size/Audited-period-1.json",["source"],"c"*64),
        ("screen_size/Review-5.json",["available"],4),
        ("screen_size/Review-5.json",["summary","scan","gap_ceiling"],5000),
        ("screen_size/Block-0.json",["end"],C.PAIRS[0][1]),
        ("screen_size/Block-0.json",["result","groups","approved","profiles","170_both","parity","unchanged_stop"],0),
        ("screen_size/Block-1.json",["result","quoted_by_asset","direct","anchors"],False),
        ("screen_size/Block-2.json",["result","scan","approvals"],100),
    ]
    for name,path,x in mutations:
        refuse("relinked "+name+"."+".".join(map(str,path)),lambda:test(*altered(mem,pins,name,path,x)))
    mixed,mixedpins=fixture(edition,"mixed")
    for missing in ("gate/window-2.json","quote_lots/Pair-2.json","screen_size/Block-2.json","screen_size/Audited-period-2.json"):
        bad={**mixed,missing:mem[missing]}
        refuse("present despite missing marker "+missing,lambda:test(bad,mixedpins))
    whole,h=fixture("14+10+10")
    for name,path,value in (("day/reviews-05.json",["period"],4),("day/Summary-14.json",["additional","periods"],8),
                            ("screen_size/Audited-period-9.json",["counts","rows"],0)):
        bad,wrong=altered(whole,h,name,path,value)
        refuse("full release "+name,lambda:C.inspect(C.Sources(bad),checks,"14+10+10",wrong,C.due_time("14+10+10")))
    return dict(study="PIP-71",scope="In-memory synthetic reports only. No claimed observations.",
                implementation_sha256=C.digest(Path(C.__file__).read_bytes()),
                fixture_sha256=C.digest(Path(__file__).read_bytes()),methods=checks.pins,
                accepted=accepted, rejected_count=len(rejected),rejected=rejected)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True,indent=2))

