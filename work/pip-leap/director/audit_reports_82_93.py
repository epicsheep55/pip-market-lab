"""Verify named receipts, immutable hashes and omissions through round 93."""
from datetime import datetime
from pathlib import Path
from collections import Counter
import json
from hashlib import sha256
from roster import LEADS
from recover_receipts import validate

HERE=Path(__file__).resolve().parent


def inspect():
    out = []
    distinct = set()
    for n in range(82,94,2):
        name=f"handoff-r{n}-{n+1}.json"
        raw=(HERE/name).read_bytes()
        packet=json.loads(raw)
        rounds=[f"r{n}",f"r{n+1}"]
        counters=Counter()
        ids=Counter()
        absent=sorted(set(LEADS)-set(packet["teams"]))
        gaps={}
        actors=0
        for team,receipt in packet["teams"].items():
            expected=set(LEADS[team].split())
            path=Path(receipt["report"])
            assert path.parent==Path("..")/team and path.suffix==".json"
            entries,digest=validate(team,path.name,rounds,expected,distinct)
            assert digest==receipt["report_sha256"]
            assert entries==receipt["receipts"]
            assert datetime.fromisoformat(receipt["lead_assignment_utc"])<datetime.fromisoformat(receipt["completion_receipt_utc"])
            actors+=len(entries)
            for stage in rounds:
                present={p for p,cases in entries.items() if stage in cases}
                assert len(present)==receipt["per_round"][stage]
                counters[stage]+=len(present)
                if present!=expected:
                    gaps[f"{team}/{stage}"]=sorted(expected-present)
                for person in present:
                    ids[(team,person)]+=1
        required=dict(lead_reports=len(packet["teams"]),workers=actors,roster=119,
                      paired=sum(k==2 for k in ids.values()),per_round=dict(counters),
                      completed=sum(counters.values()))
        assert packet["counts"]==required
        out.append(dict(name=name,sha256=sha256(raw).hexdigest(),**required,
                        absent_teams=absent,individual_gaps=gaps))
    count=sum(x["completed"] for x in out)
    assert count==len(distinct)
    return dict(completed=count,expected_if_all_present=119*12,
                lead_reports=sum(x["lead_reports"] for x in out),
                uncredited=119*12-count,round_pairs=out,
                scope="Named assignments with distinct recorded text, not independent results, simultaneous workers or CPU measurements.")


if __name__=="__main__":
    print(json.dumps(inspect(),sort_keys=True))
