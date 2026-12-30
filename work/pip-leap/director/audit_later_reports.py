"""Validate the new director rollups without modifying earlier reports."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json
from roster import LEADS
from recover_receipts import validate

HERE=Path(__file__).resolve().parent
PRIOR="9beff1d352eb35f6fc6be8094b40ea1c25c103eb2c7daf5b752a297d8f4ec6f0"


def receipt(n,answers):
    name=f"handoff-r{n}-{n+1}.json"
    raw=(HERE/name).read_bytes()
    packet=json.loads(raw)
    stages=[f"r{n}",f"r{n+1}"]
    counts=Counter()
    gaps={}
    total=paired=0
    for key,r in packet["teams"].items():
        assert key in LEADS and r["lead_assignment_utc"]<r["completion_receipt_utc"]
        path=Path(r["report"])
        assert path.parent==Path("..")/key
        roster=set(LEADS[key].split())
        entries,h=validate(key,path.name,stages,roster,answers)
        assert h==r["report_sha256"] and entries==r["receipts"]
        total+=len(entries)
        paired+=sum(len(x)==2 for x in entries.values())
        for s in stages:
            names={k for k,v in entries.items()if s in v}
            assert len(names)==r["per_round"][s]
            counts[s]+=len(names)
            if names!=roster:
                gaps[f"{key}/{s}"]=sorted(roster-names)
    expected=dict(lead_reports=len(packet["teams"]),workers=total,roster=119,
                  paired=paired,per_round=dict(counts),completed=sum(counts.values()))
    assert packet["counts"]==expected
    return dict(name=name,sha256=sha256(raw).hexdigest(),**expected,
                absent_teams=sorted(set(LEADS)-set(packet["teams"])),individual_gaps=gaps)


def audit(first,last):
    assert 94<=first<=last and first%2==0 and last%2==1
    old=(HERE/"reports-82-93.json").read_bytes()
    assert sha256(old).hexdigest()==PRIOR
    seen=set()
    historical=[receipt(n,seen) for n in range(82,94,2)]
    assert historical==json.loads(old)["round_pairs"]
    for n in range(94,first,2):
        receipt(n,seen)
    baseline=len(seen)
    rows=[receipt(n,seen) for n in range(first,last,2)]
    replies=sum(r["completed"] for r in rows)
    assert len(seen)==baseline+replies
    return dict(previous=PRIOR,first=first,last=last,earlier_count_since_82=baseline,
                completed=replies,lead_reports=sum(r["lead_reports"]for r in rows),
                uncredited=119*(last-first+1)-replies,round_pairs=rows,
                scope="Named assignments and distinct receipt text, not independent discoveries, measured activity or simultaneous use.")


def preserve(first,last):
    result=audit(first,last)
    raw=(json.dumps(result,indent=2,ensure_ascii=False)+"\n").encode()
    path=HERE/f"reports-{first}-{last}.json"
    if path.exists():
        assert path.read_bytes()==raw
    else:
        with path.open("xb")as f:
            f.write(raw)
    print(path.name,result["completed"],result["uncredited"],sha256(raw).hexdigest())
