"""Public price requests, one line per sampled token. Never generate a transaction."""
from collections import Counter
from records import ROOT,utc,finite
from stream_records import fail_unless,events
from publish_findings import dollars,md_table
from collection_note import clean

FIELDS=("buy_result","buy_impact_pct","reverse_result","reverse_impact_pct","reverse_usdc",
        "shared_break_even_usdc","shared_cushion","shared_first_debit","verified_votes")

def result(side):
    return clean(side.get("status"))if side else None

def check(side,raw,not_before,received_by):
    if result(side)!="ok":return None
    fail_unless(type(raw)is int and 0<raw<2**64 and side.get("raw")==raw
         and type(side["minimum"])is int and 0<side["minimum"]<2**64
         and finite(side["impact"])and 0<=side["impact"]<=1
         and not_before<=side["sent"]<=side["received"]<=received_by,"Invalid price observation")
    return side["impact"]

def breakdown(f,pair,finished):
    b=pair.get("buy",{})
    s=pair.get("reverse",{})
    principal=f["principal"]
    bi=check(b,principal,f["saved"],finished)
    if s:fail_unless(bi is not None,"Price missing a purchase")
    si=check(s,b.get("minimum"),b.get("received"),finished)
    if pair:
        fail_unless((pair["status"]=="ok")==bool(bi is not None and si is not None),"Price pair")
    if si is not None:fail_unless(s["received"]<=b["sent"]+12,"Stale reversal")
    shared=f["policies"]["shared"]
    fail_unless(shared["principal"]==principal and 420_000<=principal<=800_000 and shared["accepted"]
        and abs(shared["setup"]+shared["basis"]+shared["fee"]-shared["threshold"])<1e-8,"Cost arithmetic")
    return dict(buy_result=result(b),buy_impact_pct=bi,reverse_result=result(s),reverse_impact_pct=si,
        reverse_usdc=s["minimum"]/1e6 if si is not None else None,
        shared_break_even_usdc=shared["threshold"],shared_cushion=shared["cushion"],
        shared_first_debit=shared["setup"]+shared["basis"])

def rows(a,stamp,study):
    fail_unless(study in ("eight","continuity"),"price ledger")
    if not a.samples:return []
    saved={}
    for e in events(ROOT/(study+".jsonl")):
        if e["saved"]>stamp:break
        if e["kind"] not in ("ticket","skip"):continue
        k=e["cycle"],e["mint"]
        if k not in a.samples:continue
        fail_unless(k not in saved,"Duplicate second look")
        saved[k]=e
    output=[]
    for k in a.samples:
        v=a.candidates[k]["row"]
        f=a.features.get(k)
        details=saved.get(k,{})
        pair=details.get("pair",{})
        ticket=a.trials.get(k)
        x=breakdown(f,pair,details.get("saved",stamp))if f else {}
        fail_unless((not pair or f is not None)and (details.get("kind")=="ticket")==bool(ticket),
                    "Reported quote should be a matching ticket")
        out=dict(cycle=k[0],token=v["label"],at=v["at"],reference=v["reference_amount"],
           principal=f["principal"]/1e6 if f else None,paired=bool(ticket),outcome=a.second.get(k,"awaiting receipt")
           if not ticket else "admitted for observations" if ticket["watch"]else "ballot only",
           verified_votes=max(q["count"]for q in ticket["analysis"]["rules"].values())if ticket else None,**x)
        output.append(out)
    return output

def panel(a,stamp,study):
    items=rows(a,stamp,study)
    attempts=[q for q in items if q.get("buy_result")]
    return dict(samples=items,attempts=len(attempts),
       buy_ok=sum(q.get("buy_impact_pct")is not None for q in attempts),
       sell_ok=sum(q.get("reverse_impact_pct")is not None for q in attempts),
       ballots=sum(q["paired"]for q in items),
       blocked=dict(Counter(q["outcome"] for q in attempts if not q["paired"])))

def extend(before,prices):
    index={(v["cycle"],v["token"]):v for v in prices["samples"]}
    fail_unless(len(index)==len(prices["samples"]),"ambiguous symbol among samples")
    for row in before:
        info=index.get((row["cycle"],row["token"]))if row["sampled"]else None
        fail_unless(bool(info)==row["sampled"],"sampled quantity")
        if info:
            fail_unless(utc(info["at"])==row["utc"]and info["paired"]==row["paired"]
                     and info["principal"]==row["principal_usdc"],"price alignment")
            row.update({k:info.get(k)for k in FIELDS})
        yield row

def narrative(p):
    def side(v,name):
        val=v.get(name+"_impact_pct")
        if val is not None:return f"{val:.3f}%"
        status=v.get(name+"_result")
        return dict(impact="Impact check failed",busy="Scanner busy",limited="Provider limit",
            unsupported="Unsupported route").get(status,status or "—")
    li=["## Could the token be sold back immediately?",
       f"The observer recorded {p['attempts']} purchase price checks. {p['buy_ok']} passed on the buy side, "
       f"{p['sell_ok']} passed on both sides, and {p['ballots']} reached the vote. The immediate reverse check is a price inquiry, separate from an exit after the holding period.",
       "The two impact columns show a percentage only for a validated price leg. A failed check does not establish an exact percentage. The minimum resale value is in USDC. The final column is how much the shared model must recover to break even, with both deposits tied up. It includes the sale allowance. A dash means no result."]
    if p["samples"]:
        li.append(md_table(["Review","Token","Reference","New size","Buy impact","Sell impact","Minimum resale","Break-even"],
            [[v["cycle"],v["token"],dollars(v["reference"],2),dollars(v["principal"],3),side(v,"buy"),side(v,"reverse"),
             dollars(v.get("reverse_usdc"),5),dollars(v.get("shared_break_even_usdc"),5)]for v in p["samples"]]))
    return "\n\n".join(li)
