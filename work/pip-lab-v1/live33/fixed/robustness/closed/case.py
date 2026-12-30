"""Read sealed records only. Never import or execute the collector."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
STUDY = FIXED / "operator/study"
ONE = STUDY / "one"
SEAL = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
GAP = 2_125_000_000
CAP = 20_000_000_000
CYCLE = 30_000_000


def unique(items):
    d = dict(items)
    assert len(d) == len(items)
    return d


def load():
    digest = lambda f: sha256(f.read_bytes()).hexdigest()
    seals = STUDY / "Seals.json"
    assert digest(seals) == SEAL
    frozen = json.loads(seals.read_bytes(), object_pairs_hook=unique)
    assert set(frozen) == {k+".json" for k in ("Round1","Round2","Round3","Detail","Observations","Research")}
    data = {}
    for path,pin in frozen.items():
        raw = (ONE/path).read_bytes()
        assert sha256(raw).hexdigest() == pin
        data[Path(path).stem] = json.loads(raw, object_pairs_hook=unique)
    r,o,d = (data[k] for k in ("Research","Observations","Detail"))
    assert r["code"] == digest(STUDY/"release.py")
    assert r["plan"] == digest(STUDY/"Registered.md")
    key = "protocol/controls/schedule.py"
    assert r["readers"][key] == digest(FIXED/"evidence50"/key)
    assert r["scheduled"] == list("ABBABAABABBA")
    assert r["start_us"] == o["start_us"] and r["until_us"] == o["until_us"] == o["start_us"]+1_800_000_000
    assert d["halt"] is None and d["authorization"] is False
    previous = frozen["Research.json"]
    combined, sent = [], []
    for i in (1,2,3):
        batch = data[f"Round{i}"]
        assert batch["previous"] == previous and batch["halt"] is None
        assert [c["position"] for c in batch["cycles"]] == list(range(4*i-3,4*i+1))
        assert all((q["position"]-1)//4==i-1 for q in batch["requests"])
        combined.extend(batch["cycles"])
        sent.extend(batch["requests"])
        previous = frozen[f"Round{i}.json"]
    assert previous == d["terminal"] and sent == d["requests"] and combined == o["cycles"]
    return r,o,d


def read(r,o,d):
    reqs = d["requests"]
    assert all(type(q[k]) is int for q in reqs for k in ("position","slot","us","ns"))
    assert d["guard"]==d["problems"]=={}
    assert d["statuses"] == {k+"_200":v for k,v in d["counts"].items()}
    assert sum(d["counts"].values()) == 102
    assert Counter(q["kind"] for q in reqs)=={"entry":5,"price":4}
    assert d["counts"]["price"]==4 and d["counts"]["entry"]==5 and d["counts"].get("sale",0)==0
    for a,b in zip(reqs,reqs[1:]):
        assert min(b["ns"]-a["ns"],1000*(b["us"]-a["us"]))>=GAP

    key=lambda row:(row["position"],row["slot"])
    sent=unique([(key(q),q) for q in reqs])
    details=unique([(key(q),q) for q in d["details"]])
    diag=unique([(key(q),q) for q in d["diagnostics"]])
    assert set(diag)==set(details)=={(p,k) for p in range(1,13) for k in (1,2,3)}
    assert Counter(q["reason"] for q in diag.values()) == {"assigned":5,"repeat":28,"safety_refused":3}
    staged, cycles, located, first = [], [], set(), set()
    for pos,cy in enumerate(o["cycles"],1):
        assert cy["position"] == pos and [t["slot"] for t in cy["rows"]] == [1,2,3]
        start,end=cy["screen_us"],cy["review_us"]
        assert type(start) is int and type(end) is int
        assert o["start_us"]<=start<=end<o["until_us"]
        assert pos==1 or o["cycles"][pos-2]["review_us"] < start
        px = sent.get((pos,0))
        if px:
            assert px["kind"]=="price" and start<=px["us"]<=end
            located.add((pos,0))
        cycles.append(dict(position=pos, offset_us=start-o["start_us"], review_us=end-start,
                           price_us=px["us"]-start if px else None))
        phase, review = set(), set()
        for row in cy["rows"]:
            k = pos,row["slot"]
            detail,check=details[k],diag[k]
            assert row["selected"] is True and row["started"] is False
            assert (row["coin"] in first) == (check["reason"]=="repeat")
            first.add(row["coin"])
            assert detail["measures"] is None
            if row["preflight"] is not True:
                assert row["attempt"] is None and detail["dispatches"]==0 and k not in sent
                assert check["reason"] in ("repeat","safety_refused")
                assert not ({"begin_ns","finish_ns","review_ns"} & detail.keys())
                continue
            assert check["reason"]=="assigned" and check["flags"]["rate"] is True
            assert detail["dispatches"]==1 and k in sent and px
            q = sent[k]
            located.add(k)
            assert q["kind"]=="entry" and px["us"]<q["us"]<=end
            event=row["attempt"]
            method,bps=("order",74) if r["scheduled"][pos-1]=="A" else ("build",75)
            assert (event["method"],event["bps"],event["amount"])==(method,bps,row["amount"])
            assert event["event"]=="entry_refused"
            begin,finish,rv = (detail[k] for k in ("begin_ns","finish_ns","review_ns"))
            assert all(type(z) is int for z in (begin,finish,rv))
            assert px["ns"]<=begin<=q["ns"]<=finish<=rv
            phase.add(begin)
            review.add(rv)
            staged.append(dict(position=pos,slot=k[1],method=method,units=row["amount"],reason=event["reason"],
                          screen_to_dispatch_us=q["us"]-start,dispatch_to_review_us=end-q["us"],
                          price_to_phase_ns=begin-px["ns"],phase_to_dispatch_ns=q["ns"]-begin,
                          dispatch_to_end_ns=finish-q["ns"], phase_to_end_ns=finish-begin,
                          end_to_review_ns=rv-finish,phase_to_review_ns=rv-begin))
        assert len(phase)==len(review)==int(px is not None)
    assert located==set(sent) and len(staged)==5
    assert [item["reason"] for item in staged]==["entry_route_refused","entry_wrong_pool",
                                                "entry_response","entry_impact","entry_impact"]
    starts=[c["offset_us"] for c in cycles]
    gaps=[b-a for a,b in zip(starts,starts[1:])]
    slack=[CAP-z["phase_to_end_ns"] for z in staged]
    wall=[CYCLE-z["review_us"] for z in cycles]
    assert all(v>0 for v in slack+wall)
    # Fixed differences only. No simulated retry, missing reply or alternate sale.
    return dict(clock_units={"us":"UTC microseconds","ns":"monotonic nanoseconds"},
                attempts=staged, cycles=cycles, statuses=d["statuses"],
                spacing_us=gaps, elapsed_to_last_review_us=o["cycles"][-1]["review_us"]-o["start_us"],
                study_unused_at_last_review_us=o["until_us"]-o["cycles"][-1]["review_us"],
                stress=dict(phase_to_end_margin_ns=slack,screen_to_review_margin_us=wall,
                            minimum_phase_margin_ns=min(slack),minimum_wall_margin_us=min(wall),
                            mono_floor_equalities=sum(b["ns"]-a["ns"]==GAP for a,b in zip(reqs,reqs[1:]))))


def challenge():
    r,o,d=load()
    result=read(r,o,d)
    checks=0
    for table,field,value in (
            (d["details"][1],"finish_ns",0),(d["requests"][2],"ns",d["requests"][1]["ns"]+GAP-1),
            (d["statuses"],"entry_200",4),(o["cycles"][0]["rows"][1]["attempt"],"event","timeout"),
            (d["details"][2],"dispatches",0),(o["cycles"][0],"review_us",None)):
        original=table[field]
        try:
            table[field]=value
            read(r,o,d)
        except AssertionError:
            checks+=1
        finally:
            table[field]=original
    assert checks==6 and result==read(r,o,d)
    result["adverse_integrity_checks"]=checks
    return result
