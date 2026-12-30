"""Independently reconcile the fixed release page with the authorized sanitized receipts."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
OP = LAB/"operator"
B = runpy.run_path(str(HERE/"boundary.py"))
require = B["require"]
RECEIPT_PIN = "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"
MEMORY_PIN = "95c4678fcb4af847b5260bc0bef75b761a8a0db51c3746fe9e2c7d45c58f1574"
CAPTIONS = {
    "pass":"All scans", "later":"Later scans", "reports":"RugCheck reports",
    "checked":"Candidates checked", "skipped":"Skipped", "failed":"Failed checks",
    "pairs":"Quote pairs", "approved":"Approved", "entered":"Entries",
    "workers":"All 12 workers", "stale":"Expired scans", "outage":"Risk outages",
}


def load(path,digest):
    raw=path.read_bytes()
    require(sha256(raw).hexdigest()==digest,"Source differs from authorized public receipt")
    return json.loads(raw,parse_float=Decimal)


def ms(seconds):
    return int((seconds*1000).to_integral_value(rounding=ROUND_HALF_UP))


def utc(value):
    instant=datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(milliseconds=value)
    return instant.strftime("%H:%M:%S.")+f"{instant.microsecond//1000:03d} UTC"


def recompute():
    receipt=load(LAB/"field/dataset/Receipt.json",RECEIPT_PIN)
    first=load(OP/"First.json",receipt["files"]["First.json"])
    memory=load(OP/"Memory.json",MEMORY_PIN)
    require(receipt["aggregate_complete"] is True and receipt["scope"]=="final"
            and not receipt["discrepancies"],"Incomplete receipt")
    start=first["cycle"]
    require(start==receipt["before"]+1,"Incorrect release boundary")
    cycles=list(range(start,start+12))
    require(receipt["cycles"]==cycles,"Receipt chronology")
    B["check_slots"](cycles)
    total, reasons, slots=Counter(),Counter(),[]
    previous=0
    for i,cycle in enumerate(cycles):
        key=f"screens/{cycle}.json"
        row=load(OP/key,receipt["files"][key])
        c,r=row["counts"],row["row_counts"]
        require(row["cycle"]==cycle and previous<ms(row["at"])<=c["now_ms"],"Row chronology")
        previous=c["now_ms"]
        n=c["candidates"]
        require(c["reports"]+c["omissions"]==n==c["requested"]+row["skipped"]==r["matched"],
                "Candidate partition mismatch")
        require(c["complete"]+row["failed"]==c["requested"] and r["ballots"]==12*n,
                "Pair or ballot mismatch")
        if i==0:
            require(row["at"]==first["published"] and row["at"]<=first["at"]
                    and ms(first["at"])<=previous,"First receipt clocks")
            require(all(c[k]==v for k,v in first["counts"].items() if k!="now_ms")
                    and row["skipped"]==first["skipped"] and row["failed"]==first["failed"]
                    and r["approved"]==first["approved"] and r["ballots"]==sum(first["vote_counts"]),
                    "First receipt quantities")
        labels=row["label_totals"]
        require(sum(labels.values())==n and labels.get("entry_split_refused",0)==row["failed"]
                and labels.get("safety",0)+labels.get("recency",0)==row["skipped"],
                "Outcome explanation mismatch")
        reasons.update(labels)
        for k in ("candidates","reports","omissions","requested","complete"):
            total[k]+=c[k]
        for k in ("approved","entered","reference","matched","ballots"):
            total[k]+=r[k]
        total["unmatched"]+=n-r["matched"]
        total["skipped"]+=row["skipped"]
        total["failed"]+=row["failed"]
        total["workers"]+=int(c["workers"]==12)
        total["outage"]+=int(c["risk_outage"])
        fresh=bool(c["complete"] and c["fresh_until_ms"]>=c["now_ms"])
        total["stale"]+=int(bool(c["complete"]) and not fresh)
        passed=fresh and c["reports"]==n and c["workers"]==12 and not c["risk_outage"] and not c["holds"]
        require(row["technical_pass"] is passed,"Pass classification")
        total["pass"]+=int(passed)
        total["later"]+=int(i>0 and passed)
        # This sealed cohort contains only these three outcomes.
        gate="partial_reports" if c["omissions"] else "no_checks" if not c["requested"] else "no_pair"
        require(row["gate"]==gate and not c["complete"],"Unrecognized slot")
        slots.append((cycle,{"partial_reports":"Partial","no_checks":"Skipped","no_pair":"No pair"}[gate]))
    require(all(total[k]==v for k,v in receipt["totals"].items()),"Independent totals differ")
    require(total["reference"]==total["candidates"],"Not all rows were for reference")
    require(memory["input_matches"] is True and memory["count_claim_matches"] is True
            and all(memory["counts"][k]==v for k,v in memory["corrected"].items())
            and all(v==0 for v in memory["same_timestamp"].values()),"Replay evidence changed")
    return total,reasons,slots,utc(ms(row["at"])),utc(previous),memory["counts"]


def check(html: str) -> bool:
    B["check_binding"](html)
    total,reasons,slots,published,observed,replay=recompute()
    denominator=total["candidates"]
    expected={k:str(total[k]) for k in CAPTIONS}
    expected.update({
        "pass":f"{total['pass']}/12","later":f"{total['later']}/11",
        "reports":f"{total['reports']}/{denominator}","checked":f"{total['requested']}/{denominator}",
        "pairs":str(total["complete"]),"workers":f"{total['workers']}/12",
    })
    parser=B["WindowLabels"](expected)
    parser.feed(html)
    parser.close()
    require(parser.active is None and parser.seen==expected.keys(),"Missing window label")
    tree=B["BindingTree"]()
    tree.feed(html)
    tree.close()
    window=tree.single("section","window")
    tagged=[n for n in tree.nodes if "data-window" in n.attrs]
    require([n.attrs["data-window"] for n in tagged]==list(CAPTIONS),"Window metric order")
    for node in tagged:
        key=node.attrs["data-window"]
        value=node.parent
        peers=[x for x in value.parent.parts if isinstance(x,B["Element"])]
        require(value.tag=="dd" and value.inside(window) and value.text()==expected[key]
                and len(peers)==2 and peers[-1] is value and peers[0].tag=="dt"
                and peers[0].text()==CAPTIONS[key],"Window caption mismatch "+key)
    markers=[n for n in tree.nodes if "data-cycle" in n.attrs]
    require(len(markers)==12,"Cycle count")
    for node,(cycle,state) in zip(markers,slots):
        require(node.inside(window) and node.attrs["data-cycle"]==str(cycle)
                and len(node.parts)==2 and node.parts[0]==str(cycle)
                and isinstance(node.parts[1],B["Element"]) and node.parts[1].text()==state,
                "Cycle or status misplaced")
    paragraphs=[n.text() for n in tree.nodes if n.tag=="p" and n.inside(window)]
    require(paragraphs.count(f"Dashboard · Last scan published {published} and observed {observed}")==1,"Last times")
    require(f"All {reasons['entry_split_refused']} checks ended in a split-route refusal. "
            f"Pip skipped {reasons['safety']} candidates for safety and {reasons['recency']} because the recency check failed. "
            f"All {total['reference']} reviews were for reference only." in paragraphs,"Outcome explanation")
    require(not total["entered"] and
            f"The first cycle is included once in 12. Later scans cover the remaining 11. Pip recorded {total['ballots']} votes and no entries."
            in paragraphs,"First-cycle denominator")
    panel=[n for n in tree.nodes if n.tag=="section" and n.attrs.get("aria-labelledby")=="replay"]
    require(len(panel)==1,"Replay region")
    rows=[n for n in tree.nodes if n.inside(panel[0]) and n.attrs.get("class")=="row"]
    require([n.text() for n in rows]==[f"Original rule{replay['old_new_repeat']}",
                                        f"Revised rule{replay['new_new_repeat']}"],"Replay numbers")
    note=(f"The replay counted repeat labels in {replay['timeout']} timeout reviews. "
          "No labels carried over in this sample. These counts establish no recovered trades.")
    require(any(n.tag=="p" and n.inside(panel[0]) and n.text()==note for n in tree.nodes),"Replay caption")
    return True
