"""Offline reconciliation of the registration and anonymous discovery projection."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

FIXED = Path(__file__).resolve().parents[3]
ROOT = FIXED / "operator/coverage"
RESULT = "2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5"
REGISTER = "faa74ec29cf518fe2786141c362416a57a4cde67e45962e6a0f28bd7b03d1208"


def sealed(name, expected):
    blob = (ROOT / "first" / name).read_bytes()
    assert sha256(blob).hexdigest() == expected
    def unique(pairs):
        assert len(dict(pairs)) == len(pairs)
        return dict(pairs)
    return json.loads(blob, object_pairs_hook=unique)


def verify():
    r = sealed("Research.json", REGISTER)
    d = sealed("Discovery.json", RESULT)
    for file, pin in ((ROOT / "headroom.py", r["universe"]), (ROOT / "allocation.py", r["chooser"]),
                      (ROOT / "Hypothesis.md", r["registered"]), (FIXED / "operator/study/release.py", r["reader"]),
                      (FIXED / "opportunity/discovery/discover.py", r["sources"]["discover"])):
        assert sha256(file.read_bytes()).hexdigest() == pin
    assert r["scope"] == "Unfunded public discovery only"
    assert (r["positions"], r["cadence"], r["maximum_seconds"]) == (12, 30, 600)
    assert r["until_us"] - r["start_us"] == 600_000_000 and r["start_us"] - r["sealed_us"] == 4_000_000
    assert set(d) == set("activity end events halt http issues rejections".split()) and d["halt"] is None
    assert d["issues"] == d["rejections"] == {}
    events = d["events"]
    assert len(events) == 12 and type(events) is list
    # Recreate the terminal digest from four-event slices. No block files or reports read.
    previous = REGISTER
    for start in (0, 4, 8):
        block = dict(previous=previous, events=events[start:start+4])
        encoded = json.dumps(block, ensure_ascii=True, sort_keys=True, indent=1, allow_nan=False)
        previous = sha256((encoded + "\n").encode("ascii")).hexdigest()
    assert previous == d["end"]
    calls, states, geo, batches = Counter(), Counter(), Counter(), Counter()
    known = {"coin": set(), "pool": set()}
    leads = priced = inputs = slots = 0
    priority = set()
    gaps = []
    for i, e in enumerate(events, 1):
        assert set(e) == set("baseline chosen edges finish_ns finish_us health position rows start_ns start_us state".split())
        assert all(type(e[k]) is int for k in ("position", "edges", "start_us", "start_ns", "finish_us", "finish_ns"))
        assert r["start_us"] <= e["start_us"] <= e["finish_us"] < r["until_us"]
        assert 0 <= e["finish_ns"] - e["start_ns"] < 30_000_000_000
        assert e["finish_us"] - e["start_us"] < 30_000_000
        if i > 1:
            prior = events[i-2]
            gaps.append(e["start_ns"] - prior["start_ns"])
            assert gaps[-1] >= 30_000_000_000 and e["start_us"] > prior["finish_us"]
        h = e["health"]
        integers = set("expired invalid leads position priced quotes ranked reads selected watch_ids".split())
        assert set(h) == integers | set("boosts profiles new_pools trending_pools quote_1 quote_2 quote_3 slots state watch".split())
        assert all(type(h[k]) is int and h[k] >= 0 for k in integers)
        assert i == h["position"] == e["position"] and e["state"] == h["state"] == "partial"
        assert h["watch_ids"] == h["invalid"] == h["expired"] == 0 and h["watch"] == "idle"
        assert h["profiles"] == h["boosts"] == "ok"
        assert h["new_pools"] in ("ok", "deferred") and h["trending_pools"] in ("ok", "cached")
        assert h["quotes"] == (h["leads"]+29)//30 == 3
        assert (h["quote_1"], h["quote_2"], h["quote_3"]) == ("partial", "partial", "ok")
        states[e["state"]] += 1
        batches.update(h["quote_" + str(j)] for j in range(1,4))
        geo.update([h["new_pools"], h["trending_pools"]])
        gecko = sum(h[k] == "ok" for k in ("new_pools", "trending_pools"))
        assert h["reads"] == 2 + h["quotes"] + gecko
        calls.update(listing=2, dex_quotes=h["quotes"], gecko_lists=gecko)
        rows = e["rows"]
        assert len(rows) <= h["priced"] < h["leads"] <= 180
        for row in rows:
            assert set(row) == set("coin pool canonical direct ready surge tier valid".split())
            assert all(type(row[k]) is bool for k in ("canonical","direct","ready","surge","valid"))
            assert row["valid"] and type(row["tier"]) is int and 0 <= row["tier"] <= 3
            for k, seen in known.items():
                x = row[k]
                assert type(x) is int and (x in seen or x == len(seen)+1)
                seen.add(x)
        assert all(len({row[k] for row in rows}) == len(rows) for k in known)
        assert h["slots"] == "1,2,3" and h["selected"] == h["ranked"] == 3
        assert e["baseline"] == e["chosen"] and e["edges"] == 0
        for listing in (e["baseline"], e["chosen"]):
            assert type(listing) is list and len(listing) == len(set(listing)) == 3
            assert all(type(k) is int and k in {row["coin"] for row in rows} for k in listing)
        leads += h["leads"]
        priced += h["priced"]
        inputs += len(rows)
        slots += h["selected"]
        priority.update(e["baseline"])
    assert all(type(v) is int for key in ("activity","http") for v in d[key].values())
    assert dict(calls) == d["activity"] and d["http"] == {k+"_200":v for k,v in calls.items()}
    assert calls.total() == 65 <= 120 and states == {"partial":12}
    return dict(calls=dict(calls), http_200=calls.total(), issues=0, rejections=0, unresolved=0,
                screens=dict(states), complete_screens=0, gecko_states=dict(geo), batches=dict(batches),
                monotonic_gaps_ns=[min(gaps),max(gaps)], elapsed_us=events[-1]["finish_us"]-r["start_us"],
                leads=leads, priced=priced, missing_marks=leads-priced, shortlist_inputs=inputs,
                ordinals={k:len(v) for k,v in known.items()}, original_slots=slots,
                distinct_chosen=len(priority), changed_slots=0, terminal_chain_matches=True,
                per_request_uniqueness_independently_proven=False)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
