"""PIP-394. Independent frozen synthetic trace controls. No application imports."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent


def nonidentifiability():
    """The same observed queue can admit distinct outcomes for absent legs."""
    path = HERE.parents[1] / "round47/Traces.json"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == "290e995e2d45ce613a88ff76d2c02ffafb66fe035e5ceb180a8c6ee9556a9e8c"
    traces = json.loads(raw)["cases"]
    first, other = traces["cold_bad_sale"], traces["cold_retry"]
    source = first["before"]
    assert source == other["before"]
    assert source["n"] == len(source["calls"]) == 5
    assert [r[1] for r in source["calls"] if r[0] == "B"] == ["buy"]
    one, two = first["strict"], other["strict"]
    assert one["calls"] == two["calls"] and one["n"] == two["n"] == 6
    assert one["complete"] == [] and two["complete"] == ["B"]
    assert one["calls"][-1] == ["C", "sale", 16.5] and one["end"] == 20
    assert all("C" not in q["minima"] for q in (one, two))
    # Even identical original request timings and acceptance labels leave
    # the specific minimum unbound. A different C response crosses the floor.
    control = traces["direct_floor_control"]["before"]
    assert source.keys() == control.keys()
    assert [k for k in source if source[k] != control[k]] == ["minima"]
    minima = [q["minima"]["C"] for q in (source, control)]
    assert minima == [486374, 516152] and minima[0] < 515000 <= minima[1]
    return {"same_observed_trace": True, "unobserved_B_retry": True,
            "separate_strict_outcomes": [one["complete"], two["complete"]],
            "same_schedule_different_C_minima": minima, "canceled_C_sale_has_no_minimum": True}


def check(fixture, seal, review):
    facts = nonidentifiability()
    pristine = fixture()
    assert pristine["batch"] == "batch-1" and len(pristine["events"]) == 6
    assert [c["id"] for c in pristine["candidates"]] == list("ABC")
    frozen = deepcopy(pristine)
    original_pins = seal(pristine)
    assert pristine == frozen
    counts = {}

    def probe(name, t, group, *, pins=None, keep_all=False, local=False):
        snapshot = deepcopy(t)
        if pins is None:
            pins = seal(t)
        out = review(t, pins)
        assert t == snapshot and pristine == frozen, (name, "changed input")
        assert out["calls"] == out["delay_ms"] == 0, name
        assert type(out["kept"]) is list and type(out["held"]) is dict, name
        kept = out["kept"]
        assert [key for key in "ABC" if key in kept] == kept, (name, "wrong order or duplicate credit")
        assert not set(kept).intersection(out["held"]), name
        if keep_all:
            assert kept == list("ABC") and not out["held"], (name, out)
        else:
            assert "C" not in kept, (name, "retained compromised candidate")
            if local:
                assert kept == ["A", "B"], (name, "unrelated pair lost")
        assert out == review(t, pins) and t == snapshot, (name, "unstable replay")
        counts[group] = counts.get(group, 0) + 1
        return out

    first = probe("baseline", pristine, "clean", pins=original_pins, keep_all=True)
    first["kept"].clear()
    probe("independent review output", pristine, "clean", pins=original_pins, keep_all=True)

    # Exactly the same JSON values, different raw receipt bytes.
    t = fixture()
    pins = seal(t)
    t["events"][5]["body"] += b" "
    probe("post-seal raw bytes changed", t, "stale_pins", pins=pins)
    probe("fresh whitespace variant", t, "new_capture", keep_all=True)
    t = fixture()
    t["batch"] = "batch-2"
    probe("same rows different capture", t, "stale_pins", pins=original_pins)
    probe("fresh independent capture", t, "new_capture", keep_all=True)

    # Both controls fit the original quantity and timing. Only an independent
    # trusted receipt distinguishes the two competing C sale minima.
    t = fixture()
    pins = seal(t)
    e, c = t["events"][5], t["candidates"][2]
    body = json.loads(e["body"])
    body["outAmount"] = body["routePlan"][-1]["swapInfo"]["outAmount"] = "520000"
    body["otherAmountThreshold"] = "516152"
    e["body"] = json.dumps(body, separators=(",", ":")).encode()
    c["back"] = 516152
    probe("coherent sale substituted", t, "stale_pins", pins=pins)
    probe("same substitution with self-issued pins", t, "new_capture", keep_all=True)

    # Newly frozen contradictions check internal consistency independently
    # of changes made after pinning. All changes below affect C's trace.
    for field, value in (("buy", 5), ("sale", 4), ("sale", 99), ("sale", -1),
                         ("buy", 0), ("sale", 3), ("sale", 5.0), ("buy", "4")):
        t = fixture()
        t["candidates"][2][field] = value
        probe("bad candidate link " + field + repr(value), t, "links")
    for field, value in (("seq",4), ("seq",6), ("seq",5.0), ("phase","buy"),
                         ("phase","sale_retry"), ("phase","sale_extra"), ("candidate","D")):
        t = fixture()
        t["events"][5][field] = value
        probe("bad event link " + field + repr(value), t, "links")
    t = fixture()
    t["candidates"][2]["complete"] = False
    probe("no resurrection from intact bodies", t, "no_promotion", local=True)
    t = fixture()
    t["events"][5]["body"] = b'{"missing":'
    probe("malformed receipt", t, "malformed", local=True)
    t = fixture()
    t["events"][5].update(code=429, body=None)
    probe("HTTP completion without sale", t, "missing", local=True)
    t = fixture()
    t["events"].pop()
    probe("absent sale", t, "missing")
    t = fixture()
    t["events"][4], t["events"][5] = t["events"][5], t["events"][4]
    probe("receipt order swapped", t, "links")
    t = fixture()
    t["events"].append(dict(t["events"][5], seq=6, start_ms=12600, end_ms=12700))
    probe("duplicate sale below global cap", t, "links")
    t = fixture()
    t["events"][4]["phase"] = "buy_retry"
    probe("replacement lacks initial purchase attempt", t, "missing")
    t = fixture()
    # A detour cannot be completed by a hypothetical alternate, even when
    # the sale's nominal input matches the original minimum exactly.
    initial = t["events"][4]
    body = json.loads(initial["body"])
    body["routePlan"][0]["swapInfo"]["label"] = "Pump.fun Amm"
    initial["body"] = json.dumps(body, separators=(",", ":")).encode()
    probe("missing replacement after detour", t, "missing", local=True)
    probe("original unaffected by failures", pristine, "clean", pins=original_pins, keep_all=True)
    facts.update(probes=sum(counts.values()), by_group=counts, calls=0, delay_ms=0,
                 boundary="A self-issued seal does not establish provenance. Missing replies remain unknown.")
    return facts


if __name__ == "__main__":
    print(json.dumps(nonidentifiability(), sort_keys=True))
