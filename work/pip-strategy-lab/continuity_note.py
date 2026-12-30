"""Keep the separate standby sample visible without pooling earlier observations."""
import quote_note
from continuity_read import capture,summary,BEGIN,CLOSE
from eight_replay import forecasts,text_verdicts
from eight_note import NAMES,field_rows,outcomes
from records import utc
from stream_records import fail_unless
from pathlib import Path
import json

def analyze(stamp):
    a=capture(stamp)
    x=summary(a,stamp)
    from restart_note import gap_report
    if gap_report(stamp):x["complete"]="incomplete"
    replay=forecasts(stamp,a)
    return a,dict(x,forecast=replay["summary"],details=replay["diagnostics"],names=NAMES,
        prices_detail=quote_note.panel(a,stamp,"continuity")),replay

def brief(x):
    if not x["first"]:return "A separate [recovery test](Public-continuity.md) was prepared after a public observer encountered an access error."
    bills=[b for b in x["books"]if b["closed"] and not b["unresolved"]]
    positive=[b for b in bills if b["net"]>0]
    if not bills:
        result="No ledger has a fully priced round trip."
    elif not positive:
        result="None of the completed ledgers showed a net gain."
    else:
        result=f"{len(positive)} of {len(bills)} completed ledgers were positive. The ledgers overlap."
    return (f"The separate [$8 recovery check](Public-continuity.md) sampled {x['samples']} fresh candidates from later scans. "
            f"{x['pairs']} received both prices and a complete ballot, {x['quorums']} reached ten votes with both approvals, "
            f"and {x['watched']} qualified for resale measurements. {result}")

def note(x):
    z=x["forecast"]
    out=["# Checking fresh opportunities after a local read error","",
         brief(x).replace("[$8 recovery check](Public-continuity.md)","$8 recovery check").replace("[recovery test](Public-continuity.md)","recovery test"),"",
         "The earlier controls resumed on a consecutive scan after a file read failed. One study still stopped requesting new prices. "
         "This follow-up leaves those earlier results unchanged. It requires three fresh matching scans and checks that the first study already set aside this selection before asking for an independent price. "
         "A separate $8 cash ledger starts from the first verified SOL rate. The same five sets of votes, two horizons and two cost policies apply. "
         "The $0.42 minimum, 10% all-in cap, both risk approvals, ten votes and 1% price impact ceiling remain in effect.","",
         "The shared setup pays for the wrapped SOL account and one transaction separately from the token stop. It can lose more than 15% of the combined first purchase and setup. "
         "Both methods charge every modeled fee and deposit. Neither assumes a return of deposits.","",
         "## Sample","",
         f"Entry window from {utc(BEGIN)} to {utc(CLOSE)}. All times here are UTC. "
         f"Status is {x['complete']or('in progress'if x['first']else'awaiting start')}. "
         f"{x['cycles']:,} public scans, {x['reviews']:,} reviews and {x['prices']:,} measured size checks. "
         f"{x['headroom']['original']} had initial room for the original stop, and {x['headroom']['shared']} had room with the shared setup. "
         f"{sum(x['errors'].values())} recorder errors and {sum(x['excluded'].values())} excluded scans.","",
         "## What stopped a sample",""]
    out += [f"- {k} · {v}"for k,v in sorted(x["misses"].items(),key=lambda s:-s[1])]or["No missed samples recorded."]
    out+=["","## Conditional results","","| Minutes | Approach | Cost policy | 10+ | Buys | Closed | Unknown | Net | 1% worse |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    def usd(t,v):
        if t["unresolved"]or v is None:return "—"
        return ("−"if v<0 else"")+f"\u0024{abs(v):.5f}"
    for b in x["books"]:
        out.append(f"| {b['horizon']} | {NAMES[b['approach']]} | {b['policy']} | {b['quorums']} | {b['bought']} | "
             f"{b['closed']} | {b['unresolved']} | {usd(b,b['net'])} | {usd(b,b['stress'])} |")
    out.extend(["","A dash means there was no completed sequence. Open, missing and possibly stopped positions block a full result. "
             "A simulated receipt cannot establish a real sale. Do not add the rows together.","",
             f"Time Machine used seed 19 for {z['paths']:,} paths on {z['tested']} eligible market windows. "
             f"{z['both_positive']} of {z['calculations']} priced cases had two positive stressed means and sufficient prior history. "
             "These are post-observation estimates. They never change a vote. [Original price verdicts](Continuity-verdicts.txt) exclude costs.","",
             "[Inputs and votes](Continuity-reviews.csv) · [Ledger entries](Continuity-ledgers.csv) · [Protocol](Protocol.md)"])
    return "\n".join(out)

def files(d,encode,table):
    a,x,raw=analyze(d["generated"])
    fail_unless(json.dumps(d["continuity"],sort_keys=True)==json.dumps(x,sort_keys=True),"recovery mismatch")
    keys=["cycle","token","utc","original_votes","reference_usdc","decline","sampled",
          "eligible","sol_usd","principal_usdc","paired"]
    for p in ("original","shared"):keys+=[p+"_margin",p+"_cost_ok"]
    for k in NAMES:keys+=[k+"_yes",k+"_nominated"]
    keys+=["status",*quote_note.FIELDS]
    return {"Public-continuity.md":encode(note(x)+"\n\n"+quote_note.narrative(x["prices_detail"])),"Continuity-reviews.csv":table(quote_note.extend(field_rows(a),x["prices_detail"]),keys),
              "Continuity-ledgers.csv":table(outcomes(x)),"Continuity-verdicts.txt":encode(text_verdicts(raw))},raw
