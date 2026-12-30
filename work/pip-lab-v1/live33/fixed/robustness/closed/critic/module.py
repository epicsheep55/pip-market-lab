"""Closed-study timing evidence. Read only six sealed JSON files and hash source bytes."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json


STUDY = Path(__file__).resolve().parents[3] / "operator/study"
SEAL = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
M = 1_000_000


def read_seals():
    raw = (STUDY / "Seals.json").read_bytes()
    assert sha256(raw).hexdigest() == SEAL
    pins = json.loads(raw)
    assert set(pins) == {"Research.json", "Round1.json", "Round2.json", "Round3.json",
                         "Detail.json", "Observations.json"}
    evidence = {}
    for name, digest in pins.items():
        payload = (STUDY / "one" / name).read_bytes()
        assert sha256(payload).hexdigest() == digest
        evidence[name] = json.loads(payload)
    research, detail, obs = (evidence[n+".json"] for n in ("Research", "Detail", "Observations"))
    assert research["code"] == sha256((STUDY / "release.py").read_bytes()).hexdigest()
    prior = pins["Research.json"]
    cycles, starts = [], []
    for r in range(1,4):
        name = f"Round{r}.json"
        packet = evidence[name]
        assert packet["previous"] == prior and packet["halt"] is None
        prior = pins[name]
        cycles.extend(packet["cycles"])
        starts.extend(packet["requests"])
    assert prior == detail["terminal"] and starts == detail["requests"]
    assert cycles == obs["cycles"] and [c["position"] for c in cycles] == list(range(1,13))
    return cycles, starts, detail


def run():
    cycles, starts, detail = read_seals()
    totals = detail["counts"]
    assert detail["statuses"] == {k+"_200":v for k,v in totals.items()}
    assert sum(totals.values()) == 102 and not detail["guard"] and not detail["problems"]
    assert Counter(r["kind"] for r in starts) == {"entry":5, "price":4}
    assert totals["entry"] == 5 and totals.get("sale", 0) == 0
    details = {(r["position"],r["slot"]):r for r in detail["details"]}
    rows = {(c["position"],r["slot"]):r for c in cycles for r in c["rows"]}
    assert len(rows) == len(details) == len(detail["details"]) == 36 and rows.keys() == details.keys()
    assert sum(d["dispatches"] for d in details.values()) == sum(bool(r["attempt"]) for r in rows.values()) == 5
    before, after, tail, limits, sides, reasons = [], [], [], [], [], []
    for prev, start in zip(starts, starts[1:]):
        gap = min((start["us"] - prev["us"])*1000, start["ns"] - prev["ns"])
        assert gap >= 2125*M
        if start["kind"] != "entry":
            continue
        key = start["position"], start["slot"]
        r, d = rows[key], details[key]
        attempt = r["attempt"]
        assert r["started"] is False and r["preflight"] is True
        assert d["dispatches"] == 1 and d["measures"] is None
        assert attempt["event"] == "entry_refused"
        assert prev["position"] == start["position"]
        phase, sent, finish, review = d["begin_ns"], start["ns"], d["finish_ns"], d["review_ns"]
        assert phase <= sent < finish <= review
        assert all(t % M == 0 for t in (phase,sent,finish,review))
        before.append((sent-phase)//M)
        after.append((finish-sent)//M)
        tail.append((review-finish)//M)
        limits.append(max(0, (prev["ns"]+2125*M-phase)//M))
        sides.append(attempt["method"])
        reasons.append(attempt["reason"])
    assert Counter(sides) == {"order":4,"build":1}
    assert Counter(reasons) == dict(entry_impact=2,entry_route_refused=1,entry_response=1,entry_wrong_pool=1)
    assert before == [578,2703,0,938,1063] and after == [94,94,141,78,125]
    assert tail == [2156,31,46,62,31] and limits == [563,2703,0,938,1047]

    # Feasibility witnesses only. Assign either side a short unobserved response
    # interval while keeping every recorded send, finish and review unchanged.
    for shorter in ("order","build"):
        offsets = [16 if method == shorter else 62 for method in sides]
        assert all(0 < offset < bound for offset,bound in zip(offsets,after,strict=True))
    # First entry's Jupiter wait branches, stated in ms from the previous mark.
    # The missing admission timestamp could be early or already eligible.
    elapsed = (starts[1]["ns"] - starts[0]["ns"])//M
    wall_us = starts[1]["us"] - starts[0]["us"]
    assert (elapsed, wall_us) == (2140, 2141412)
    for arrival, delay in ((1578,548),(2125,0)):
        assert elapsed-before[0] < arrival
        assert delay == (2126-arrival if arrival < 2125 else 0)
        assert arrival+delay <= elapsed and 1000*(arrival+delay) <= wall_us
    return dict(http_200=sum(totals.values()), entry_200=totals["entry"], refusals=dict(Counter(reasons)),
                stage_to_send_ms=before, send_to_finish_ms=after, finish_to_review_ms=tail,
                pacing_floor_ms=limits, compatible_rankings=2, compatible_waits_ms=[548,0])
