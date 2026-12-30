"""Reader-facing literal eight-dollar comparison, separate from the earlier profiles."""
from __future__ import annotations

import quote_note
from eight_read import capture,summary,OPEN,CLOSE,RULES,MAIN,POLICIES,HORIZONS
from eight_replay import forecasts,text_verdicts
from records import utc,ROOT
from stream_records import fail_unless

NAMES={"pip":"Pip","strength_pool":"Strength and pool stability",
       "strength_repeat":"Strength and repeat turnover","early":"Early trend","pullback":"Pullback"}
METHOD={"original":"Both deposits inside stop","shared":"Shared setup paid first"}

def money(x):
    if x is None:return "—"
    return ("−"if x<0 else "")+f"\u0024{abs(x):.4f}"
def finished(b):
    return b["net"]if b["closed"]and not b["unresolved"]else None
def analyze(stamp):
    a=capture(stamp)
    z=summary(a,stamp)
    from restart_note import gap_report
    if gap_report(stamp):z["complete"]="incomplete"
    result=forecasts(stamp,a)
    return a,dict(z,forecast=result["summary"],details=result["diagnostics"],names=NAMES,
         prices_detail=quote_note.panel(a,stamp,"eight")),result

def short(x):
    if not x["first"]:return "The independent [exact $8 comparison](Eight-dollars.md) has no observations in this snapshot."
    active="recorded"if x["complete"]else "has recorded"
    label="second look"if x["samples"]==1 else "second looks"
    base=(f"The separate [exact $8 comparison](Eight-dollars.md) {active} {x['samples']:,} {label}. "
        f"{x['prices']:,} reached sizing and {x['pairs']:,} produced verified two-way prices. "
        f"{x['quorums']:,} reached ten votes with both risk approvals on a fresh ballot. ")
    booked={(e["cycle"],e["mint"])for b in x["books"]for e in b["entries"]}
    priced={(e["cycle"],e["mint"])for b in x["books"]for e in b["entries"]if e["net"]is not None}
    if not booked:return base+"No simulated purchase passed all the checks."
    if not priced:return base+f"None of the {len(booked)} distinct simulated purchase windows has a complete exit."
    outcomes=[b for b in x["books"]if finished(b)is not None and b["net"]>0]
    if not outcomes:return base+"No completed strategy ledger showed a net gain."
    return base+f"{len(outcomes)} of 20 overlapping strategy and cost combinations finished positive in this sample. These are conditional price estimates."

def field_rows(a):
    for k,c in a.candidates.items():
        r=c["row"]
        f=a.features.get(k)
        ticket=a.trials.get(k)
        z=dict(cycle=k[0],token=r["label"],utc=utc(r["at"]),original_votes=len(r["yes"]),
               reference_usdc=r["reference_amount"],decline=c["earlier"],
               sampled=k in a.samples,eligible=(a.samples.get(k)or{}).get("eligible"),
               sol_usd=(a.rates.get(k)or{}).get("sol"),
               principal_usdc=f["principal"]/1e6 if f else None,paired=bool(ticket))
        for p in POLICIES:
            z[p+"_margin"]=f["policies"][p]["accepted"]if f else None
            z[p+"_cost_ok"]=ticket["policies"][p]["accepted"]if ticket else None
        for name in RULES:
            result=ticket["analysis"]["rules"][name]if ticket else {}
            z[name+"_yes"]=result.get("count")
            z[name+"_nominated"]=name in ticket["selected"]if ticket else None
        z["status"]=("selected for exit checks"if ticket["watch"]else"no measured entry")if ticket else a.second.get(k,"pending")
        yield z

def outcomes(x):
    for b in x["books"]:
        yield {k:b[k]for k in ("approach","policy","horizon","quorums","nominated","bought","closed","positive",
             "unresolved","fees","locked","control_net","lead","sol_change")}|dict(
             conditional_net=finished(b),without_best=b["without_best"]if not b["unresolved"]else None,
             adverse_sale=b["stress"]if not b["unresolved"]else None)

def note(x):
    leader=next(q for q in x["books"]if q["main"])
    stages=x["screen"]
    a=x["headroom"]
    blocks=x["misses"]
    quote=" · ".join(f"{k} {n:,}"for k,n in sorted(blocks.items(),key=lambda y:-y[1]))or "None recorded"
    raw=sum(y["lead"]for y in x["books"])
    lines=["# Can an $8 wallet use a different route?",
       short(x).replace("[exact $8 comparison](Eight-dollars.md)","exact $8 comparison"),
       "The comparison looks at later scans of tokens previously rejected at a different order size. "
       "The original rejection stands. It requires the original safety evidence, fresh quotes and a new ballot on the actual simulated input. No real order was requested.",
       "## From scan to resale",
       f"Recorded {x['reviews']:,} reference reviews across {x['cycles']:,} scans. {stages.get('eligible',0):,} met the initial criteria. "
       f"The study sampled {x['samples']:,}. Of those, {x['prices']:,} reached the cost check. "
       f"{a['original']:,} had initial room for the stop with both deposits included and {a['shared']:,} with the shared setup. "
       "Passing that test cannot guarantee an acceptable quote.",
       f"At least one rule nominated a simulated purchase with a feasible two-way quote in {x['watched']:,} reviews. "
       f"The records include {x['sales']:,} sale checks including unsuccessful measurements and {x['pending']:,} pending checks.",
       "### Why a second look stopped",quote,
       "## Separate cash ledgers",
       "The primary comparison is strength and pool stability over 15 minutes. "
       f"It had {leader['nominated']} nominations, {leader['closed']} priced exits and {leader['unresolved']} unresolved holdings under the shared setup. "
       "A dash means no completed return. A positive estimate can still fail the study rules.",
       "| Minutes | Votes used | Setup | Bought | Closed | Unknown | Net | With 1% worse exits |",
       "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for b in x["books"]:
        lines.append(f"| {b['horizon']} | {NAMES[b['approach']]} | {METHOD[b['policy']]} | {b['bought']} | "
            f"{b['closed']} | {b['unresolved']} | {money(finished(b))} | {money(b['stress']if not b['unresolved']else None)} |")
    machine=x["forecast"]
    lines+=["",f"{raw} of 20 comparisons passed the internal evidence checks. All use overlapping data. "
       "Only a verified and complete same-sample control counts as a comparison with the original votes. "
       "This does not compare against every scan in the live system. Ledger results omit changes in the value of the native fee reserve. See the separate SOL change column.",
       "## Time Machine",
       f"Seed 19 · {machine['paths']:,} price paths · {machine['tested']} market windows. "
       f"{machine['both_positive']} of {machine['calculations']} cost and horizon combinations had two positive stressed means with adequate history. "
       "They compare resampled paths with earlier nonoverlapping price windows, using a further 1% reduction in sale proceeds. "
       "A forecast can never supply a vote or a missing price. See [calculator output](Eight-verdicts.txt) for the unadjusted price verdicts.",
       "## What changes",
       "A wrapped SOL account is paid for with the same $8 and charged once in a continuing ledger. The standard cost check includes both deposits in the first token’s 15% stop. "
       "The alternative allocates the shared account separately and charges one extra network allowance. "
       "It can lose more than 15% of the combined setup and first purchase. Both scenarios count all spendable costs, include everything in the initial 10% cap, and assume no deposit recovery. "
       "The original $0.42 minimum remains. Costs are allowances under the project rules.",
       "Each approach has its own simulated book. A missing price or a possible intervening stop leaves that holding unresolved. "
       "The sample is selective and overlaps other experiments. Do not add results together.",
       "The recorded period is "+utc(OPEN)+" to "+utc(CLOSE)+" for new entries. Status is "+(x["complete"]or ("in progress"if x["first"]else"awaiting start"))+
       f". There were {sum(x['errors'].values())} observer errors and {sum(x['excluded'].values())} excluded scans. The status describes collection only. It does not certify complete sales.",
       "[Inputs and votes](Eight-reviews.csv) · [Book results](Eight-ledgers.csv) · [Full protocol](Protocol.md)"]
    if x["errors"]:
        lines.extend(["## Coverage qualification",
             "This recorder logged an error. Under the preset rule a clean comparison with the control is now unavailable. Results here are diagnostic only. [Check when coverage resumed](Collection.md)."])
    return "\n\n".join(lines[:10])+"\n\n"+"\n".join(lines[10:12+len(x["books"])])+"\n\n"+"\n\n".join(lines[13+len(x["books"]):])

def files(d,encode,table):
    a,x,raw=analyze(d["generated"])
    from json import dumps
    fail_unless(dumps(d["eight"],sort_keys=True)==dumps(x,sort_keys=True),"eight snapshot mismatch")
    keys=["cycle","token","utc","original_votes","reference_usdc","decline","sampled",
          "eligible","sol_usd","principal_usdc","paired"]
    for p in POLICIES:keys+=[p+"_margin",p+"_cost_ok"]
    for k in RULES:keys+=[k+"_yes",k+"_nominated"]
    keys+=["status",*quote_note.FIELDS]
    return dict({"Eight-dollars.md":encode(note(x)+"\n\n"+quote_note.narrative(x["prices_detail"])),
               "Eight-reviews.csv":table(quote_note.extend(field_rows(a),x["prices_detail"]),keys),
               "Eight-ledgers.csv":table(outcomes(x)),
               "Eight-verdicts.txt":encode(text_verdicts(raw))}),raw
