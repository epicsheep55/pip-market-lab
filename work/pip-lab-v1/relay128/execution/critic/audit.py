"""PIP-437. Offline adversarial checks of evidence custody and redaction."""
from collections import Counter
from copy import deepcopy
import json
import re


def no_echo(value, markers):
    """Apply even to failure reports. Return neither submitted data nor pins."""
    wire = json.dumps(value, ensure_ascii=False, allow_nan=False)
    assert not any(m in wire for m in markers)
    assert not re.search(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])", wire)


def duplicate(raw, field, injected):
    """Create a conflicting escaped spelling hidden by a last-key-wins reader."""
    key = json.dumps(field).encode("ascii")
    escaped = ('"\\u%04x' % ord(field[0])).encode("ascii") + key[2:]
    assert key != escaped and json.loads(key) == json.loads(escaped)
    contaminated = raw.replace(key+b":", escaped+b":"+json.dumps(injected).encode("ascii")+b","+key+b":", 1)
    assert contaminated != raw and json.loads(contaminated) == json.loads(raw)
    return contaminated


def one_controller(trace, review):
    """Generate the entire report from the same input, without a receipt."""
    common = ("observation", "cycle", "asset", "pool", "network", "venue", "quote",
              "principal", "review_ms")
    receipt = {k: review[k] for k in common}
    receipt.update(pair_complete=True, strict_pair=True)
    for i, side in enumerate(("buy", "sale")):
        event = trace["events"][i]
        q = json.loads(event["body"])
        receipt[side] = dict(
            side=side, attempt=i, status="ok", input_raw=q["inAmount"], output_raw=q["outAmount"],
            minimum_raw=q["otherAmountThreshold"], requested_bps=event["slip_bps"],
            reported_bps=q["slippageBps"], impact_pp=str(q["priceImpact"]),
            requested_ms=review["origin_ms"] + event["start_ms"],
            received_ms=review["origin_ms"] + event["end_ms"], expires_ms=None, route_ok=True)
    return receipt


def check(fixture, inspect):
    groups = Counter()
    marker = "invented_probe_31"
    markers = {marker, "routePlan", "swapInfo", "ammKey"}

    def probe(p, group, expect=False):
        trace = p["trace"]
        for candidate in trace["candidates"]:
            markers.update([candidate["mint"], candidate["pool"]])
        for e in trace["events"]:
            markers.update([e["src"], e["dst"]])
        before = deepcopy(p)
        out = inspect(p)
        assert before == p, group
        assert type(out) is dict and out["matched"] is expect, (group, groups[group]+1)
        assert type(out["reasons"]) is list and bool(out["reasons"]) is (not expect)
        assert all(type(why) is str and why.strip() for why in out["reasons"])
        assert all(out[k] is False for k in ("live_authority","trusted","admissible"))
        assert all(type(out[k]) is int and out[k] == 0
                   for k in ("verified_trades","official_credit","calls","delay_ms"))
        no_echo(out, markers)
        assert out == inspect(deepcopy(p))
        groups[group] += 1
        return out

    # A matching claim can be manufactured without the original receipt.
    # Positive comparisons are possible under identical controller custody.
    for n in (1,2,3):
        base = fixture(n)
        markers.add(base["trace"]["batch"])
        for e in base["trace"]["events"]:
            for hop in json.loads(e["body"])["routePlan"]:
                markers.add(hop["swapInfo"]["ammKey"])
        control = probe(base, "control", True)
        assert probe(deepcopy(base), "copied", True) == control
        p = fixture(n)
        p.pop("receipt")
        p["receipt"] = one_controller(p["trace"], p["review"])
        assert probe(p, "single_controller", True) == control

    for side in (0,1):
        for field,bad in (("inAmount","1"), ("otherAmountThreshold","0"),
                          ("priceImpact",-2), ("swapInfo",{}), ("ammKey",marker)):
            p = fixture()
            e = p["trace"]["events"][side]
            e["body"] = duplicate(e["body"], field, bad)
            probe(p,"escaped_duplicate")
    for where,field,value in (("packet","trusted",True), ("receipt","independent",True),
                              ("review","official_credit",1), ("trace","sha256","d"*64),
                              ("buy","witness",marker), ("sale","digest","c"*64)):
        p = fixture()
        target = p if where == "packet" else p["receipt"][where] if where in ("buy","sale") else p[where]
        target[field] = value
        probe(p,"pasted_assurance")
    for section in ("trace","receipt","review"):
        p = fixture()
        p[section] = fixture(2)[section]
        probe(p,"cross_capture")
    p = fixture()
    p["review"]["observation"] = p["review"]["cycle"] = 99
    p["receipt"] = one_controller(p["trace"], p["review"])
    probe(p,"counterfeit_anchor")
    p = fixture()
    for field in ("origin_ms", "market_ms", "migration_ms", "review_ms"):
        p["review"][field] += 1
    p["receipt"] = one_controller(p["trace"], p["review"])
    probe(p,"counterfeit_anchor")
    p = fixture()
    p["receipt"]["sale"]["status"] = marker
    probe(p,"error_redaction")
    p = fixture()
    p["trace"]["events"][1]["body"] = b'{"priceImpact":' + marker.encode("ascii")
    probe(p,"error_redaction")
    return {"checks":sum(groups.values()), "groups":dict(groups),
            "single_controller_matches":groups["single_controller"], "trusted_matches":0,
            "verified_trades":0, "live_authority":False,
            "disproof":"One party can reproduce all receipt fields from the trace and review alone.",
            "next":"Compare against an independently retained, earlier record outside the submitter's control."}
