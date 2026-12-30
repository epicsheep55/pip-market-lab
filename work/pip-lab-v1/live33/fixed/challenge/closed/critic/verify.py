"""Closed evidence only. Never load the operator module or reproduce a quote."""
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

FIXED = Path(__file__).resolve().parents[3]
STUDY = FIXED / "operator/study"
SEALED = STUDY / "one"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    def unique(items):
        assert len(dict(items)) == len(items)
        return dict(items)
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def privacy(records, hashes):
    names, text = set(), set()
    def visit(x):
        if type(x) is dict:
            names.update(x)
            for v in x.values():
                visit(v)
        elif type(x) is list:
            for v in x:
                visit(v)
        elif type(x) is str:
            text.add(x)
    visit(records)
    # Pin all 149 independently reviewed schema keys, including the reader paths.
    assert sha256("\n".join(sorted(names)).encode("ascii")).hexdigest() == (
        "3833de325eaff0193ba00e3780b0a2af423a9c67c9556a446895b026bd843ca6")
    allowed = set(("1,2,3 8.00 A B assigned balance_no_pause build cached contract_refused deferred "
                   "entry entry_impact entry_refused entry_response entry_route_refused entry_wrong_pool "
                   "fixed idle largest_refused live lp_lock_refused no_pause ok order partial price real "
                   "repeat safety_refused").split())
    allowed.update({"Anonymous reference cases only", "no wallet, no fees, no signing", "public-only reference 1"})
    assert text - hashes == allowed


def verify():
    manifest = STUDY / "Seals.json"
    assert digest(manifest) == "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
    pins = read(manifest)
    assert set(pins) == {"Research.json", "Observations.json", "Detail.json",
                         "Round1.json", "Round2.json", "Round3.json"}
    assert all(digest(SEALED / k) == v for k, v in pins.items())
    r, obs, d = (read(SEALED / (k + ".json")) for k in ("Research", "Observations", "Detail"))
    code = STUDY / "release.py"
    assert r["code"] == digest(code) and r["plan"] == digest(STUDY / "Registered.md")
    assert r["trial"] == digest(STUDY.parent / "trial02.json")
    paths, = [ast.literal_eval(n.value) for n in ast.parse(code.read_bytes()).body
              if type(n) is ast.Assign and ast.unparse(n.targets[0]) == "SOURCES"]
    assert r["pins"] == {k: digest(FIXED / v) for k, v in paths.items()}
    assert len(r["readers"]) == 7 and all(digest(FIXED / "evidence50" / k) == v for k, v in r["readers"].items())
    privacy([read(SEALED / k) for k in pins],
            {r["code"], r["plan"], r["trial"], *pins.values(), *r["pins"].values(), *r["readers"].values()})
    assert r["scheduled"] == list("ABBABAABABBA") and r["network_retries"] == 0
    assert r["profile"]["reference_only"] is True and r["profile"]["funded"] is False
    assert all(r["profile"][k] is False for k in ("authorized", "connected", "armed", "pending"))
    assert obs["start_us"] == r["start_us"] and obs["until_us"] == r["until_us"]
    previous = pins["Research.json"]
    for i in range(3):
        name = f"Round{i+1}.json"
        pack = read(SEALED / name)
        assert pack["previous"] == previous and pack["halt"] is None
        assert pack["cycles"] == obs["cycles"][4*i:4*i+4]
        assert pack["requests"] == [a for a in d["requests"] if 4*i < a["position"] <= 4*i+4]
        previous = pins[name]
    assert d["terminal"] == previous and d["authorization"] is False and d["halt"] is None
    assert not d["guard"] and not d["problems"]
    assert sum(d["counts"].values()) == 102
    assert d["statuses"] == {k + "_200": v for k, v in d["counts"].items()}
    assert Counter(x["kind"] for x in d["requests"]) == {"entry": 5, "price": 4}
    assert all(set(x) == {"kind", "ns", "us", "position", "slot"} for x in d["requests"])
    assert len(obs["cycles"]) == len(d["screens"]) == 12
    rows = [(c["position"], row) for c in obs["cycles"] for row in c["rows"]]
    assert len(rows) == len(d["diagnostics"]) == len(d["details"]) == 36
    seen, observed, refusals, attempts, labels = set(), [], Counter(), Counter(), Counter()
    for (p, row), diag, item in zip(rows, d["diagnostics"], d["details"], strict=True):
        assert set(row) == set("coin pool amount selected preflight started slot attempt".split())
        assert all(type(row[k]) is int and 1 <= row[k] <= 8 for k in ("coin", "pool"))
        assert row["selected"] is True and row["started"] is False
        assert (p, row["slot"]) == (diag["position"], diag["slot"]) == (item["position"], item["slot"])
        assert set(diag) == set("position slot yes votes flags faults chart_ready macro_observed target_8 reason rug".split())
        assert set(diag["rug"]) <= {"largest_refused", "lp_lock_refused", "contract_refused"}
        assert len(diag["votes"]) == 12 and all(type(x) is bool for x in diag["votes"].values())
        assert all(type(x) is bool for x in diag["flags"].values())
        assert diag["faults"] == 0 and sum(diag["votes"].values()) == diag["yes"]
        assert item["measures"] is None
        repeated = row["coin"] in seen
        seen.add(row["coin"])
        a = row["attempt"]
        if a is None:
            assert diag["reason"] == ("repeat" if repeated else "safety_refused")
            assert row["preflight"] is (None if repeated else False)
            assert item["dispatches"] == diag["yes"] == 0
            continue
        assert not repeated and diag["reason"] == "assigned" and row["preflight"] is True
        assert {k for k, v in diag["votes"].items() if v} == {"MIGRATION", "RUG_GUARD"}
        assert diag["flags"]["macro"] is True and diag["votes"]["MACRO_CHIEF"] is False
        assert set(a) == {"amount", "bps", "event", "method", "reason"}
        assert a["event"] == "entry_refused" and item["dispatches"] == 1
        assert (a["method"], a["bps"]) == (("order", 74) if r["scheduled"][p-1] == "A" else ("build", 75))
        assert a["amount"] == row["amount"] and a["amount"] != diag["target_8"]
        attempts[a["method"]] += 1
        refusals[a["reason"]] += 1
        labels[diag["target_8"]] += 1
        observed.append((p, row["slot"]))
    assert observed == [(q["position"], q["slot"]) for q in d["requests"] if q["kind"] == "entry"]
    assert len(seen) == 8 and attempts == {"order": 4, "build": 1}
    assert refusals == {"entry_route_refused": 1, "entry_wrong_pool": 1, "entry_response": 1, "entry_impact": 2}
    assert labels == {600000: 3, 400000: 2}
    return dict(sealed_files=6, source_pins=len(paths), reader_pins=len(r["readers"]),
                http_200=102, distinct_ordinals=len(seen), entries=dict(attempts), reasons=dict(refusals),
                verified_pairs=0, after_cost_sales=0, approvals=0, numerical_impacts=0,
                native_size_matches=0, authorization=False, provider_bodies_retained=False)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
