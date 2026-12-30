"""Explain later large price observations without scoring them as unavailable trades."""
from stream_records import events,fail_unless
from eight_stream import Upstream,SMALL,PRIOR,score,ceiling
from records import utc,ROOT
from reference_lab import GATES,FLOWS
from strategy import market_key
from eight_lab import RULES,OPEN,CLOSE

FIELDS=("cycle","coin","mint","pair","utc","minutes","delay_seconds","jump_pct","original_votes","reference_amount",
        "screen","size_screen","problem","flow_votes","extra_votes","possible","eligible","checks")

def ceiling_detail(r,doc):
    flow=len(FLOWS&set(r["yes"]))
    extra=max(sum(doc["scores"][k]is True for k in slots)for slots in RULES.values())
    return dict(flow_votes=flow,extra_votes=extra,possible=len(GATES)+flow+extra,eligible=list(ceiling(r,doc)))

def matched(cases,when):
    ref={}
    out=[]
    later=[r for r in cases if r["study"]=="Later"and r["group"]=="safety"and r.get("upper")]
    needs={(r["cycle"],r["mint"])for r in later}
    if not needs:return []
    for e in events(PRIOR):
        if e["saved"]>when:break
        if e["kind"]=="cycle":
            for row in e["rows"]:
                key=row["cycle"],row["mint"]
                if key in needs:ref[key]=row,e["screen"][row["mint"]]
    older=Upstream(SMALL)
    states={}
    for e in events(SMALL):
        if e["saved"]>when:break
        older.ingest(e)
        if e["kind"]!="cycle":continue
        for row in e["rows"]:
            key=row["cycle"],row["mint"]
            if key not in needs:continue
            r,label=ref[key]
            fail_unless({k:v for k,v in row.items()if k!="problem"}==r,"reference alignment")
            state=dict(size_screen=e["screen"][r["mint"]],problem=row.get("problem"))
            if OPEN<=r["at"]<CLOSE:
                doc=score(r,older.history[r["mint"]],r["at"],older.warn)
                state.update(ceiling_detail(r,doc))
            states[key]=state
    traces={k:[]for k in needs}
    for tag,file in [("reference",PRIOR),("smaller",SMALL),("eight",ROOT/"eight.jsonl"),("recovery",ROOT/"continuity.jsonl")]:
        if not file.is_file():continue
        for t in events(file):
            if t["saved"]>when:break
            kind=t["kind"]
            if kind not in ("ticket","skip"):continue
            key=t["cycle"],t.get("mint")
            if key not in needs:continue
            traces[key].append(tag+" "+("paired"if kind=="ticket"else t["status"]))
    for r in later:
        key=r["cycle"],r["mint"]
        row,reason=ref[key]
        fail_unless(market_key(row)==(r["mint"],r["pair"],r["quote"],r["dex"])and r["at"]==row["at"],
                    "matching market")
        fail_unless(0<=r["elapsed"]-r["minutes"]*60<=120,"Revisit delay")
        info=states.get(key,{})
        out.append(dict(cycle=r["cycle"],coin=r["coin"],mint=r['mint'],pair=r['pair'],utc=utc(r["at"]),minutes=r["minutes"],
            delay_seconds=round(r["elapsed"]-r["minutes"]*60,2),jump_pct=r["move"],original_votes=len(row["yes"]),
            reference_amount=row["reference_amount"],screen=reason,**info,checks=traces[key]))
    return out

def describe(rows):
    if not rows:return ""
    from publish_findings import md_table
    t=md_table(["Review","Token","Min","Price change","Original votes","Earlier check","Best possible","Later observations"],
         [[r["cycle"],r["coin"],r["minutes"],f"{r['jump_pct']:.1f}%",r["original_votes"],r.get("problem")or r["screen"],
           str(r["possible"])if r.get("possible")is not None else"—",", ".join(r["checks"])or"No price record"]for r in rows])
    return ("## Later price moves of at least 17%\n\nEach row passed the initial contract and migration screen. "
        "Best possible assumes all seven mandatory roles approved a new price. It keeps the original Smart Money and Volume Flow votes and adds the strongest set of three votes from the five exact $8 strategies, including the original roster. A dash means the review fell outside that experiment or could not be matched. "
        "It uses only prior or current evidence and does not grant a single new YES. A result below ten rules out these alternatives for this reading. "
        "Even ten or more would still require fresh prices, approvals and the affordability check. Missing follow-ups limit coverage. These examples were selected after the price move and are not a strategy.\n\n"+t+
        "\n\nThe [detail table](Later-moves.csv) gives the delay from the target to the scanner reading, up to two minutes. Eligible lists only strategies that could reach ten with the required holder or developer evidence. A price record can be a skipped check. It is never proof of a purchase.")
