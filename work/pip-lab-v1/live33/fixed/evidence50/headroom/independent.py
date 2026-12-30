"""Independent discovery-only scoring. No caller for any service or external stream."""
from collections import Counter
from itertools import product
from pathlib import Path
from runpy import run_path
from hashlib import sha256

ROOT=Path(__file__).resolve().parent
RULES=ROOT.parents[1]/"operator/coverage"
ARCHIVE=ROOT/"AllocationAudit.txt"
PINS={"Hypothesis.md":"e1f0b8b51d725f7b5c0f0b674c82d0c6dee04fcc0b72b2d51ebd777eb3527eeb",
      "allocation.py":"d2d62f33e7cf57c0fefaa1fa86dff97ac573dc01d9067a7668674f7bc80562d3"}


def require(ok):
    if not ok:
        raise ValueError("Uncertain or inconsistent paired record")


def ordinal(x):
    return type(x) is int and 0<x<2**31


def bound(edges):
    # Any set of positions can use at most its distinct neighbors, plus
    # one contribution per remaining position. Minimize over the 4096 subsets.
    best=len(edges)
    for mask in range(1<<len(edges)):
        use=set()
        for i,s in enumerate(edges):
            if mask>>i & 1:
                use.update(s)
        best=min(best,len(use)+len(edges)-mask.bit_count())
    return best


def options(rows,baseline,seen,previous_protection):
    """Only original information determines legal repeat slots."""
    require(type(rows) is list and type(baseline) is list and len(baseline)<=3)
    require(all(ordinal(m) for m in baseline) and len(set(baseline))==len(baseline))
    for row in rows:
        require(type(row) is dict and set(row)=={"coin","pool","tier","ready","direct","canonical","valid","surge"})
        require(ordinal(row["coin"]) and ordinal(row["pool"]) and
                type(row["tier"]) is int and 0<=row["tier"]<=3 and
                all(type(row[k]) is bool for k in ("ready","direct","canonical","valid","surge")))
    lookup={x["coin"]:x for x in rows}
    require(len(lookup)==len(rows) and all(m in lookup and lookup[m]["valid"] for m in baseline))
    pools=Counter(x["pool"] for x in rows)
    locked=previous_protection | {m for m in baseline if
            lookup[m]["ready"] or lookup[m]["surge"] or lookup[m]["tier"]==3}
    require(all(pools[lookup[m]["pool"]]==1 for m in baseline))
    victims=[m for m in baseline[1:] if m in seen and m not in locked]
    # Stable sort, later equal-tier slot first, without using the operator's sort tuple.
    victims.sort(key=lambda m:baseline.index(m),reverse=True)
    victims.sort(key=lambda m:lookup[m]["tier"])
    candidates=[x for x in rows if x["coin"] not in seen and x["coin"] not in baseline
                and x["canonical"] and x["valid"] and pools[x["pool"]]==1 and x["tier"]>=1]
    for key in ("direct","ready","tier"):
        candidates.sort(key=lambda x:x[key],reverse=True)
    legal=[(baseline.index(v),x["coin"]) for v in victims for x in candidates
           if lookup[v]["tier"]<=x["tier"] and (not lookup[v]["direct"] or x["direct"])]
    return legal,locked,len(victims)


def count(events,*,no_extra_reads=False,check_choice=True):
    require(type(events) is list and 1<=len(events)<=12)
    old,other,protected=set(),set(),set()
    incomplete=False
    traces=[]
    possibilities=[]
    additions={}
    occupied_slots=0
    for i,event in enumerate(events,1):
        require(type(event) is dict and type(event["position"]) is int and event["position"]==i)
        if event["rows"] is None:
            incomplete=True
            continue
        require(not incomplete and event["state"] in ("empty","selected","complete","partial"))
        base=event["baseline"]
        require((event["state"]!="empty") or not base)
        raw,protected,repeat_count=options(event["rows"],base,old,protected)
        possibilities.append({m for slot,m in raw})
        available=[(slot,m) for slot,m in raw if m not in other]
        changed=base.copy()
        if available:
            slot,m=available[0]
            changed[slot]=m
            additions[m]=i
        if check_choice:
            require(type(event["chosen"]) is list and all(ordinal(m) for m in event["chosen"]))
            require(changed==event["chosen"] and type(event["edges"]) is int and len(available)==event["edges"])
        require(len(changed)==len(base) and (not base or changed[0]==base[0]))
        for j,m in enumerate(base):
            if m not in old or m in protected:
                require(changed[j]==m)
        old.update(base)
        other.update(changed)
        require(old<=other)
        occupied_slots+=len(base)
        traces.append(dict(position=i,partial=event["state"]=="partial",slots=len(base),
            repeat_slots=repeat_count,original_edges=len(raw),available_edges=len(available),
            original_options=len(possibilities[-1]),chosen=changed))
    final=[x-old for x in possibilities]
    upper=bound(final)
    actual=other-old
    require(len(actual)<=upper and len(actual)==len(set(additions)-old))
    counts={}
    for tag,flag in (("complete",False),("partial",True)):
        which={r["position"] for r in traces if r["partial"]==flag}
        counts[tag]=dict(positions=len(which),slots=sum(t["slots"] for t in traces if t["position"] in which),
            opportunity_screens=sum(bool(t["available_edges"]) for t in traces if t["position"] in which),
            changes=sum(i in which for i in additions.values()),
            retained=sum(additions[m] in which for m in actual))
    full=len(traces)==12 and no_extra_reads is True
    return dict(positions=len(traces),slots=occupied_slots,unresolved=12-len(traces),
         partial=counts["partial"]["positions"],control=len(old),rotated=len(other),
         control_lost=len(old-other),replacements=len(additions),only_earlier=len(additions)-len(actual),
         additional=len(actual),upper=upper,
         screens_with_option=sum(bool(t["available_edges"]) for t in traces),
         screens_with_baseline_option=sum(bool(e) for e in possibilities),
         screens_with_final_outsider=sum(bool(e) for e in final),coverage=counts,
         conditional_on_observed_lists=True,verdict=("withheld" if not full else
            "met" if len(actual)>=2 else "below_two"),
         cause=("unverified_or_incomplete" if not full else "ceiling_below_two" if upper<2 else
            "policy_below_two" if len(actual)<2 else "two_or_more"),traces=traces)


def check_source():
    for name,digest in PINS.items():
        path=ARCHIVE if name=="allocation.py" else RULES/name
        if sha256(path.read_bytes()).hexdigest()!=digest:
            raise ValueError("Changed operator source")
    return run_path(str(ARCHIVE))


def row(k,tier=1,**features):
    return dict(coin=k,pool=k+100,tier=tier,direct=False,canonical=True,ready=False,surge=False,valid=True)|features


def event(position,base,others=(),state="selected"):
    return dict(position=position,rows=[*base,*others],baseline=[r["coin"] for r in base],state=state)


def proof():
    op=check_source()
    # Exact legal option order, direct-only edges and leader/protection.
    previous={1,2,3}
    comparisons=0
    for tier,incoming,direct,new_direct,surge,ready,prior,canonical,valid in product(
          range(4),range(4),*([(False,True)]*7)):
        group=[row(1),row(2,tier,direct=direct,surge=surge,ready=ready),row(3,3),
               row(4,incoming,direct=new_direct,canonical=canonical,valid=valid)]
        locked={2} if prior else set()
        base=[1,2,3]
        ours=options(group,base,previous,locked)[0]
        theirs=op["decide"](group,base,previous,previous,locked)
        assert theirs==([1,4,3] if ours else base,len(ours))
        comparisons+=1
    assert comparisons==2048
    def contrast(events):
        independent=count(events,no_extra_reads=True,check_choice=False)
        for trace,record in zip(independent["traces"],events):
            record.update(chosen=trace["chosen"],edges=trace["available_edges"])
        confirmed=count(events,no_extra_reads=True)
        assert confirmed==independent
        counterpart=op["evaluate"](events)
        for k in counterpart:
            if k!="positions_by_case":
                assert counterpart[k]==confirmed[k],k
        return confirmed
    def full(events):
        return events+[event(j,[],state="empty") for j in range(len(events)+1,13)]
    base=[row(1),row(2),row(3)]
    trap=full([event(1,base),event(2,base,[row(5),row(4)]),event(3,base,[row(5)],"partial")])
    greedy=contrast(trap)
    assert (greedy["upper"],greedy["additional"],greedy["screens_with_option"])==(2,1,1)
    assert greedy["traces"][1]["chosen"]==[1,2,5]
    # Ready outranks direct at equal tier. Direct was required for slot 3, so
    # slot 3 can take only the direct candidate. Rank order breaks the last tie.
    direct=base[:2]+[row(3,direct=True)]
    observed=full([event(1,base),event(2,direct,[row(7,2,ready=True),row(8,direct=True)]),
                   event(3,base,[row(10,direct=True),row(9,ready=True)],"partial")])
    paired=contrast(observed)
    assert paired["traces"][1]["chosen"]==[1,2,8] and paired["traces"][2]["chosen"]==[1,2,9]
    assert paired["verdict"]=="met" and paired["coverage"]["partial"]["retained"]==1
    assert count(observed)["verdict"]=="withheld"
    leader=base[:1]+[row(2,surge=True),row(3,ready=True)]
    keep=contrast(full([event(1,leader),event(2,base,[row(4,3)])]))
    assert keep["upper"]==0
    dup=contrast(full([event(1,base),event(2,base,[row(4,pool=121),row(5,pool=121)])]))
    assert dup["upper"]==0
    prior=contrast(full([event(1,base),event(2,base,[row(4)]),event(3,[row(1),row(2,3),row(4)],[row(5)])]))
    assert prior["additional"]==prior["upper"]==0 and prior["only_earlier"]==1
    cutoff=observed[:3]+[dict(position=i,rows=None) for i in range(4,13)]
    interrupted=contrast(cutoff)
    assert interrupted["verdict"]=="withheld" and interrupted["additional"]==2
    # An invalid suffix must not contribute slots to a stopped run.
    gap=observed[:1]+[dict(position=2,rows=None)]+observed[2:3]+[dict(position=i,rows=None) for i in range(4,13)]
    # Reproduce the operator's previous inert allocation helper by removing
    # only the new suffix guard and verifying the exact original digest.
    data=ARCHIVE.read_bytes()
    earlier=data[:data.index(b"    require(type(events) is list")]+data[data.index(b"    old=set()"):]
    assert sha256(earlier).hexdigest()=="bf509d7f2b7265869a70b04df5fd512adb9b4b0960511ac9c74b283b2d8e9c6e"
    old={}
    exec(compile(earlier,"<prior inert allocation>","exec"),old)
    original=old["evaluate"](gap)
    assert original["positions"]==1 and original["slots"]==6
    for compare in (count,op["evaluate"]):
        try:
            compare(gap)
        except ValueError:
            pass
        else:
            raise AssertionError("Resumed after closure")
    # Projection safeguards are independent of eligibility flags from the producer.
    for defect in ("duplicate_baseline_pool","unrecognized_state"):
        malformed=full([event(1,[row(1),row(2)])])
        for record in malformed:
            record.update(chosen=record["baseline"].copy(),edges=0)
        if defect=="duplicate_baseline_pool":
            malformed[0]["rows"][1]["pool"]=101
        else:
            malformed[0]["state"]="missing"
        assert op["evaluate"](malformed)["positions"]==12
        try:
            count(malformed)
        except ValueError:
            pass
        else:
            raise AssertionError(defect)
    keep_keys=("control","rotated","replacements","only_earlier","additional","upper","verdict","cause",
               "screens_with_baseline_option","screens_with_option","coverage")
    return dict(exhaustive_decisions=comparisons,additional_audit_guards=["duplicate_baseline_pool","unrecognized_state"],
        example={name:{k:value[k] for k in keep_keys} for name,value in
                 (("greedy",greedy),("partial",paired),("later_baseline",prior),("interrupted",interrupted))},
        malformed_suffix=dict(original_positions=original["positions"],original_slots=original["slots"],
                              valid_prefix_slots=3,independent="rejected"))
