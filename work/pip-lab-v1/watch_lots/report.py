"""Verify the four saved releases and render the no-request coverage report."""
from pathlib import Path
import sys
import json
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import observe as ob
import match as m
sys.path.pop(0)


def render(pin, final):
    d=ob.HERE
    ob.verified(pin)
    m.need(time.time() >= ob.bounds(3)[1]+30)
    b=ob.local(d/"Summary.json")
    m.need(m.sha(b)==final)
    summary=json.loads(b)
    m.need(summary["pin"]==pin and len(summary["parts"])==len(summary["states"])==4)
    windows=[]
    ag=[]
    use=[]
    for n,h in enumerate(summary["parts"]):
        f=d/f"Window-{n}.json"
        span=f"{14+2*n}:15–{16+2*n}:15"
        state=summary["states"][n]
        if h=="missing":
            m.need(not f.exists() and state=="not_observed")
        else:
            v=ob.local(f)
            m.need(m.sha(v)==h)
            q=json.loads(v)
            m.need(q["window"]==n and q["pin"]==pin and q["state"]==state and q["utc"]>=ob.bounds(n)[1]+30)
            span=f"[{span}]({f.name})"
        if state!="measured":
            windows.append(f"| {span} | {state.replace('_',' ')} | — | — | — | — | — |")
            continue
        ag.append(m.validate(q["result"]))
        use.append(n)
        c=ag[-1]["pairs"]
        info=ag[-1]["scope"]
        total=c["exact"]+c["larger"]+c["smaller"]
        windows.append(f'| {span} | Measured | {info["rows"]:,} | {info["pools"]} | {c["starts"]} | {total} | {c["exact"]} |')
    m.need(summary["available"]==use)
    if ag:
        for section, nos in summary["total"].items():
            m.need(all(set(a[section])==set(nos) for a in ag))
            m.need(nos=={k:sum(a[section][k] for a in ag) for k in nos})
        m.validate(summary["total"])
        info=summary["total"]["scope"]
        c=summary["total"]["pairs"]
        x=summary["total"]["detail"]
        compared=c["smaller"]+c["larger"]+c["exact"]
        eligible=x["exact_at_42_goal"]+x["exact_at_62_goal"]
        m.need(eligible==c["exact_fit"])
        finding=(f'{c["exact"]} of {c["starts"]} opening quantities matched a later recorded sale minimum.' if c["starts"] else
                 "No market met all opening requirements. The matching question remains untested.")
        tiers=("At least one smaller tier matched its illustrative amount and quantity." if eligible else
               "Neither smaller tier has a confirmed match at its illustrative amount and quantity.")
        table=[]
        for name, label in (("tie","Tied observation time"),("absent","No return to the same pool"),
                ("backwards","Cycle did not advance"),("unpriced","No usable price or changed market details"),
                ("mistimed","Request clock outside the window"),("unknown_scale","Missing unit precision"),
                ("scale_conflict","Conflicting unit precision"),("smaller","Would leave tokens unpriced"),
                ("larger","Needs more tokens than the original minimum"),("exact","Same quantity")):
            table.append(f"| {label} | {c[name]} |")
        results=f"""
## Opening evidence

{info["pools"]} pool-periods appeared. {info["no_opening"]} had no early visit, {info["no_guard"]} had no qualifying early risk and migration check, and {info["no_quote"]} passed those checks but never had a usable price at the same review. The remaining {c["starts"]} starts include {info["start_direct"]} USDC and {info["start_bridged"]} wrapped SOL markets. These are quote denominations. The record cannot prove the intervening route.

| Opening amount | Starts | Exact quantity later | Also matches illustrative tier |
|---|---:|---:|---:|
| 0.42 USDC | {c["at_floor"]} | {x["exact_at_42"]} | {x["exact_at_42_goal"]} |
| 0.62 USDC | {c["at_middle"]} | {x["exact_at_62"]} | {x["exact_at_62_goal"]} |
| 0.82 USDC | {c["at_cap"]} | {x["exact_at_82"]} | {x["idle_82_at_cap"]} |
| Other | {c["at_other"]} | {x["exact_other"]} | 0 |

The other amounts include {x["at_50"]} at 0.50 and {x["at_75"]} at 0.75 USDC. The highest illustrative tier already uses the whole 82¢ ceiling before any costs, even at parity. {tiers}

## What happened to the first later visit?

| Outcome | Starts |
|---|---:|
{chr(10).join(table)}

Within the {c["unpriced"]} unpriced outcomes, {x["changed_route"]} had changed market attributes, {x["no_full"]} lacked a full quote and {x["later_invalid"]} lacked other required details. A repeat is selected before its price is inspected. A better subsequent visit cannot fill a gap.

The quantity comparison was possible on {compared} pairs. Of these, {c["same_input"]} had equal principal and {c["not_larger_input"]} had a later principal no greater than the first. In {c["bounded"]} pairs the two inequalities held together. The new purchase used at most the original principal and the later reverse minimum did not exceed that new purchase. That minimum cannot show even a pre-cost surplus. Unequal quantities still cannot price the original lot.

Of {c["exact"]} exact pairs, {c["exact_guard"]} had both guard readings again. {x["also_reverse_clock"]} also met the 15–25 minute delay between sale requests. The later minimum exceeded the original principal in {c["positive"]} cases, equaled it in {x["equal_input"]} and was lower in {x["lower_input"]}. Against the original immediate reverse minimum, {x["higher_back"]} were higher, {x["equal_back"]} were equal and {x["lower_back"]} were lower.
"""
        if not c["starts"]:
            resolution="The opening conditions need more evidence before testing repeated prices."
        elif not c["exact"]:
            resolution="Stop using these repeated purchase checks as a substitute for later sale prices. A new study would need the original quantity deliberately re-priced at a fixed delay."
        else:
            resolution="A repeat can price the same raw quantity. A separately verified sample still needs correct sizing, route continuity, dollar conversion and all costs."
    else:
        m.need(summary["total"] is None)
        finding="All four blocks were unavailable. There is no estimate of matching frequency."
        results=""
        resolution="Restore coverage before considering a new experiment. Leave this sample missing."
    return f"""# Did the later price cover the same number of tokens?

**{finding}** {resolution}

28 December 2026 · UTC · {len(ag)} of four periods measured. This checks observation-only sale estimates in USDC, before network and setup charges. These observations cannot authorize trades or establish dollar profit.

| Window | Status | Reviews | Pools | Starts | Priced pairs | Exact |
|---|---|---:|---:|---:|---:|---:|
{chr(10).join(windows)}

Each pool contributes its first qualifying two-way estimate in the opening 90 minutes per block. Follow it to the first review 15–25 minutes later. A pool can recur in other periods. Counts are dependent. A dash indicates unavailable data. The original screen cannot approve a real swap in watch-only mode.
{results}
## Evidence

[Method](Plan.md) · [Frozen inputs](Design.json) · [Count summary](Summary.json) · [Independent scope check](../teams/fresh_venue_fit/PIP-126.md) · [Second calculator](../teams/watch_lot_check/Review.md) · [Synthetic tests](test_watch.py) · [Source challenge](../teams/watch_parse_check/Review.md)

The public reader retained totals only. The second calculator received temporary anonymous projections. Its tally had to match for every measured period. A complete result is still a comparison of two published indications. There is no signer, market request or order placement in this study.
"""


if __name__=="__main__":
    text=render(*sys.argv[1:])
    dest=ob.HERE/"README.md"
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(text.encode())
    m.need(ob.local(dest)==text.encode())
    print("report",m.sha(text.encode()),text.splitlines()[2])
