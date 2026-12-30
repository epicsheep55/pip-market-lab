"""Read operator-supplied public aggregates and the fixed evidence criteria only."""
from hashlib import sha256
from json import loads, dumps
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
LIVE=HERE.parents[1]
PINS={
    "field/Brief.md":"2557ba92cf59013d249747944a66905dba462e888cec6b83f38599e66dcd942f",
    "operator/Protocol.md":"61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb",
    "operator/First.json":"ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "operator/observe.py":"acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
    "readiness/decision.py":"8ac81dc5a37be785da8602a7e63adc693a730632c1cda03877319d595740536d",
    "readiness/controls/sequence.py":"c24fc6e79a6e523e91b3285561c991ca4b662a4316f60cc96012c8bbddc7c955",
    "readiness/Review.md":"15e674e96c6f05704473bba1bc12032e0ffdd4fa14512b719c08e291c2546b1c",
    "evidence50/Result.json":"b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6",
}
for name,pin in PINS.items():
    if sha256((LIVE/name).read_bytes()).hexdigest()!=pin:
        raise ValueError("Reviewed study changed "+name)

# observe.py is a fixed description of the projection. Never execute it.
PRIOR=run_path(str(LIVE/"readiness/decision.py"))
FIRST=loads((LIVE/"operator/First.json").read_bytes())
GUIDE=loads((LIVE/"evidence50/Result.json").read_bytes())
START=FIRST["cycle"]
END=START+11


def encode(data):
    return (dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False,indent=2)+"\n").encode()


def first():
    c=FIRST["counts"]
    check=PRIOR["assess"](c)
    assert START==17738 and c["candidates"]==c["reports"]==FIRST["vetoed"]==FIRST["skipped"]==3
    assert FIRST["approved"]==FIRST["failed"]==c["complete"]==c["requested"]==0
    assert FIRST["vote_counts"]==[12]*3 and c["workers"]==12
    assert not c["risk_outage"] and check["state"]=="no_checks"
    assert GUIDE["score"][0]==[1,4] and GUIDE["score"][3]==[0,100]
    return dict(cycle=START,reports=[c["reports"],c["candidates"]],vetoed=FIRST["vetoed"],
                approved=FIRST["approved"],skips=FIRST["skipped"],requested=c["requested"],
                complete=c["complete"],workers=c["workers"],technical=check["state"],
                qualification_upper_bound=0,credit_added=0,source=PINS["operator/First.json"],
                basis="All three rows were vetoed. No outcome with a veto can qualify.")


def count(value,ceiling=3):
    if type(value) is not int or not 0<=value<=ceiling:
        raise ValueError("Expected an observed count")
    return value


def row_summary(data,cycle,bounds):
    """Only retain metrics useful to the evidence ruling."""
    if type(data) is not dict or type(data.get("cycle")) is not int or data["cycle"]!=cycle:
        raise ValueError("Wrong scheduled cycle")
    c=data["counts"]
    verdict=PRIOR["assess"](c)
    if verdict["state"]!=data["gate"] or verdict["technical_pass"] is not data["technical_pass"]:
        raise ValueError("Diagnostic disagreement")
    n=count(c["candidates"])
    complete=count(c["complete"],n)
    required=count(c["requested"],n)
    if count(data["skipped"],n)+required!=n or count(data["failed"],n)+complete!=required:
        raise ValueError("Reader partition changed")
    rc=data["row_counts"]
    # collect() uses a Counter. Increment-only fields with no hits are absent.
    if type(rc) is not dict:
        raise ValueError("Absent row summary")
    matched=count(rc.get("matched",0),n)
    if count(rc.get("unmatched",0),n)+matched!=n:
        raise ValueError("Unaccounted candidate")
    risk=count(rc.get("risk_yes",0),matched)
    preliminary=count(rc.get("preliminary",0),risk)
    half=count(rc.get("pair_50",0),matched)
    fresh=count(rc.get("fresh_rows",0),matched)
    if any(preliminary>count(rc.get(role,0),matched) for role in ("MIGRATION","RUG_GUARD","MACRO_CHIEF")):
        raise ValueError("Infeasible preliminary count")
    if risk>min(rc.get("RUG_GUARD",0),rc.get("MACRO_CHIEF",0)):
        raise ValueError("Infeasible risk approvals")
    if n and any(field not in rc for field in ("approved","entered","ballots","maximum_yes")):
        raise ValueError("Missing approval census")
    lower,upper=bounds(matched,complete,preliminary,half,fresh)
    return dict(cycle=cycle,n=n,matched=matched,risk_yes=risk,preliminary=preliminary,
                pair_50=half,fresh_rows=fresh,joint=[lower,upper],
                approved=count(rc.get("approved",0),n),entered=count(rc.get("entered",0),n),
                gate=verdict["state"],technical_pass=verdict["technical_pass"])


def cases(packet,bounds):
    """One entry per scheduled cycle, including None for each gap."""
    keys=list(range(START,END+1))
    if type(packet) is not dict or list(packet)!=keys or any(type(k) is not int for k in packet):
        raise ValueError("Unfixed order or missing slot placeholders")
    original=first()
    positions=[]
    summary=[]
    absent=[]
    invalid=[]
    for slot,cycle in enumerate(keys,1):
        item=packet[cycle]
        if item is None or item=={}:
            absent.append(cycle)
            positions.append(dict(slot=slot,kind="missing" if item is None else "empty",batch=None))
            continue
        report=row_summary(item,cycle,bounds)
        summary.append(report)
        counts=item["counts"]
        if cycle==START:
            # Both readings cover one publication. Observation time may differ.
            if (item["at"]!=FIRST["published"] or report["approved"]!=original["approved"] or
                report["risk_yes"] or report["preliminary"] or item["skipped"]!=original["skips"] or
                item["failed"]!=FIRST["failed"] or any(FIRST["counts"][k]!=counts[k] for k in
                 ("candidates","complete","fresh_until_ms","requested","risk_outage"))):
                raise ValueError("First publication differs from its frozen evidence")
            counts=FIRST["counts"]
        if PRIOR["assess"](counts)["state"]=="invalid":
            invalid.append(cycle)
            positions.append(dict(slot=slot,kind="invalid",batch=None))
        else:
            positions.append(dict(slot=slot,kind="observed" if report["n"] else "zero_candidates",
                                  batch=counts))
    first_position=positions[0] if positions[0]["batch"] is None else dict(
        slot=1,kind="observed",batch=FIRST["counts"])
    technical=PRIOR["summarize"](positions,PRIOR["freeze_first"](first_position))
    totals={k:sum(s[k] for s in summary) for k in
            ("n","matched","risk_yes","preliminary","pair_50","fresh_rows","approved","entered")}
    positive=[s["cycle"] for s in summary if s["preliminary"]]
    gaps=sorted(set(absent+invalid+[s["cycle"] for s in summary if s["matched"]!=s["n"]]))
    earliest=min(positive) if positive else None
    lower=sum(s["joint"][0] for s in summary)
    upper=sum(s["joint"][1] for s in summary)
    return dict(
        window=[START,END],first=original,screen_gaps=absent,unknown_or_unmatched=gaps,
        technical_passes=technical["all_12"],later_passes=technical["slots_2_to_12"],
        projected_rows=summary,observed_totals=totals,possible_joint_rows=[lower,upper],
        earliest_positive_cycle_in_observed_projections=earliest,
        earlier_coverage_gap=any(c<earliest for c in gaps) if earliest else None,
        original_candidate_order_retained=False,independent_original_verified=False,
        milestone=GUIDE["score"][0],fresh_sales=GUIDE["score"][3],credit_added=0,
        live_authority=False,next_action=GUIDE["next_action"],
        limitation="The range concerns preliminary, half-dollar coverage and clock flags together. It cannot establish price receipts, approval provenance or eligibility.")
