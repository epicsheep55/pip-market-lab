"""Reproduce the paired discovery totals without running the original selector."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

BASE=Path(__file__).resolve().parents[3]/"operator/coverage"


def read(file,digest):
    raw=file.read_bytes()
    if sha256(raw).hexdigest()!=digest:
        raise ValueError("changed evidence "+file.name)
    return json.loads(raw)


def facts():
    out=read(BASE/"Outcome.json","35e0c6fc5f375fd75ec667467fdf4a4a5387dfea50f820feb2568dce769a2c6a")
    seals=out["hashes"]
    data={k:read(BASE/"first"/k,v) for k,v in seals.items()}
    doc=data["Discovery.json"]
    previous="Research.json"
    for n in range(3):
        name=f"Block{n+1}.json"
        assert data[name]=={"events":doc["events"][4*n:4*n+4],"previous":seals[previous]}
        previous=name
    assert doc["end"]==seals[previous] and not doc["halt"]
    assert data["Research.json"]["scope"]=="Unfunded public discovery only"
    assert doc["activity"]==out["actual_calls"]==dict(dex_quotes=36,gecko_lists=5,listing=24)
    assert out["profit_estimate"] is None and out["market_credit"]==0 and out["no_extra_screen_reads"]
    seen=set()
    protected=set()
    hints=[]
    tiers=[]
    all_hints=set()
    exposed=[]
    ranked=set()
    rows=[]
    for i,(event,c) in enumerate(zip(doc["events"],out["positions_by_case"],strict=True),1):
        assert event["position"]==c["position"]==i and event["state"]=="partial" and c["partial"]
        a,b=event["baseline"],event["chosen"]
        assert a==b and len(set(a))==len(a)==3 and not c["changed"]
        assert event["edges"]==c["eligible_slot_pairs"]==0
        universe={r["coin"]:r for r in event["rows"]}
        ranked.update(universe)
        initial={k for k,r in universe.items() if r["tier"]>0 and r["canonical"]}
        all_hints.update(initial)
        tiers.append(universe[38]["tier"])
        assert len(universe)==len(event["rows"])==c["ranked"] and len(initial)==c["eligible"]
        assert set(a)<=initial
        if 2<=i<=4:
            assert [(j,k) for j,k in enumerate(a,1) if k in seen]==[(1,43)]
        other=initial-seen-set(a)
        assert all(not universe[k]["ready"] for k in other)
        if other:
            hints.append(i)
        if i==2:
            assert other=={31,38}
        if i==7:
            assert initial=={24,25,31,32,43} and initial<=seen
            assert initial-set(a)=={24,32} and universe[a[1]]["tier"]==2
            assert all(universe[k]["tier"]==1 for k in initial-set(a))
        for j,k in enumerate(a,1):
            r=universe[k]
            if r["ready"] or r["surge"] or r["tier"]>=3:
                protected.add(k)
            if k in seen and k not in protected:
                exposed.append((i,j,k))
        rows.append((len(universe),len(initial),len(set(a)-seen),len(set(a)&seen)))
        seen.update(a)
    assert hints==[1,2,3,4] and exposed==[(2,1,43),(7,2,25)]
    assert len(all_hints)==13 and all_hints-seen=={38} and tiers==[2,2,1,1]+[0]*8
    assert len(seen)==out["control"]==out["rotated"]==12 and len(ranked)==45
    assert len(rows)==out["partial"]==out["positions"]==12 and sum(r[3] for r in rows)==24
    assert out["additional"]==out["control_lost"]==out["screens_with_option"]==out["replacements"]==0
    assert out["slots"]==36 and not out["unique_pass"] and out["complete_paired_stream"]
    times=[doc["events"][0]["start_us"],doc["events"][-1]["finish_us"]]
    assert [datetime.fromtimestamp(t//1000000,timezone.utc).isoformat() for t in times]==[
        "2026-12-30T14:47:20+00:00","2026-12-30T14:52:50+00:00"]
    return rows


if __name__=="__main__":
    print("ranked, eligible, first selections, repeated selections")
    print(facts())
