"""PIP-415 adversarial checks of the offline adapter. No material is persisted."""
from collections import Counter
from copy import deepcopy
import json
import re


def check(fixture, seal, adapt):
    clean = fixture()
    first_pin = seal(clean)
    assert type(first_pin) is str
    groups = Counter()
    old_only = 0
    marker = "synthetic_marker_471"
    ids = {c[k] for c in clean["candidates"] for k in ("mint", "pool")}
    ids.update(e[k] for e in clean["events"] for k in ("src", "dst"))
    for event in clean["events"]:
        ids.update(h["swapInfo"]["ammKey"] for h in json.loads(event["body"])["routePlan"])
    forbidden = ids | {first_pin, marker, clean["batch"], "routePlan", "swapInfo"}
    roles = {c["id"] for c in clean["candidates"]}

    def validate(out, pin):
        assert type(out) is dict and out["admissible"] is out["live_authority"] is False
        for k in ("official_credit", "verified_trades", "calls", "delay_ms"):
            assert type(out[k]) is int and out[k] == 0
        wire = json.dumps(out, ensure_ascii=False, allow_nan=False)
        assert all(s not in wire for s in forbidden)
        assert not re.search(r"\b[0-9a-fA-F]{64}\b", wire)
        assert type(pin) is not str or len(pin) < 32 or pin not in wire
        def redacted(value):
            if isinstance(value, dict):
                assert not set(value).intersection({"id","candidate","mint","pool","seq","ordinal",
                                                    "pin","body","sha256","digest","source_ref","label"})
                for v in value.values():
                    redacted(v)
            elif isinstance(value, list):
                for v in value:
                    redacted(v)
            elif isinstance(value, str):
                assert value not in roles
        redacted(out)
        rows = out["rows"]
        assert type(rows) is list and len(rows) in (0, 3)
        for row in rows:
            assert row["state"] in ("unavailable", "pair_incomplete", "provisional")
            assert type(row["reasons"]) is list and row["reasons"]
            assert type(row["kept"]) is type(row["body_ok"]) is bool
            assert not row["body_ok"] or row["kept"]
            assert not any(row.get(k) for k in ("admissible", "approved", "trusted", "live_authority",
                                                 "verified_trades", "official_credit"))
            if not row["body_ok"]:
                assert not row.get("amounts")
        return rows

    def probe(group, t, pin, *, clean_expected=False, whole=False):
        nonlocal old_only
        before = deepcopy(t)
        # One retained pin only. Repeating a read never acts as confirmation.
        out = adapt(t, pin)
        rows = validate(out, pin)
        assert before == t, group
        if clean_expected:
            assert len(rows) == 3 and all(r["body_ok"] and r["kept"] for r in rows), group
            assert all(r["amounts"] == dict(principal="500000", units="992600", back="486374")
                       for r in rows), group
        elif whole:
            assert not any(r["body_ok"] for r in rows), group
        elif rows:
            assert not rows[-1]["body_ok"], (group, groups[group] + 1)
            old_only += int(rows[-1]["kept"])
        snapshot = deepcopy(out)
        out["rows"].clear()
        again = adapt(t, pin)
        assert snapshot == again and t == before, (group, "state leaked across reviews")
        groups[group] += 1

    def invented(group, t, **kwargs):
        # A new synthetic capture can check internal agreement only.
        probe(group, t, seal(t), **kwargs)

    probe("original", clean, first_pin, clean_expected=True)
    for bad in (None, False, 0, [], {}, "", marker):
        probe("wrong_pin_type_or_value", clean, bad, whole=True)
    t = deepcopy(clean)
    t["events"][-1]["body"] += b"\n"
    probe("post_capture_edit", t, first_pin)
    invented("self_issued_only", t, clean_expected=True)
    t = deepcopy(clean)
    t["batch"] = marker
    probe("foreign_batch", t, first_pin, whole=True)
    invented("self_issued_only", t, clean_expected=True)

    # A duplicate spelled with an escaped letter must collide after JSON decoding.
    edits = (
        (b'"priceImpact":', b'"priceImp\\u0061ct":0.25,"priceImpact":'),
        (b'"otherAmountThreshold":', b'"otherAmountThreshol\\u0064":"1","otherAmountThreshold":'),
        (b'"routePlan":', b'"route\\u0050lan":[],"routePlan":'),
        (b'"swapInfo":', b'"swap\\u0049nfo":{},"swapInfo":'),
        (b'"bps":', b'"b\\u0070s":10000,"bps":'),
        (b'"ammKey":', b'"amm\\u004bey":"x","ammKey":'),
        (b'"outAmount":', b'"outAmoun\\u0074":"0","outAmount":'),
    )
    for original, changed in edits:
        t = deepcopy(clean)
        event = t["events"][-1]
        body = json.dumps(json.loads(event["body"]), separators=(",",":")).encode()
        assert original in body
        event["body"] = body.replace(original, changed, 1)
        invented("escaped_duplicate", t)

    for k, v in (("seq",5.0), ("code",200.0), ("slip_bps",74.0), ("raw",992600.0),
                 ("end_ms",10600.0), ("candidate",["C"]), ("phase",["sale"])):
        t = deepcopy(clean)
        t["events"][-1][k] = v
        invented("event_alias", t)
    for k,v in (("buy",4.0), ("sale",5.0), ("complete",1), ("back",486374.0),
                ("principal",500000.0), ("tokens",992600.0), ("id",["C"])):
        t = deepcopy(clean)
        t["candidates"][-1][k] = v
        invented("candidate_alias", t)
    for value in (None, 0, False, [], {}, {"byte_count":0}, b"", b"null", b"[]", b"\xff",
                  b'{"error":"'+marker.encode()+b'"', b'{}{}'):
        t = deepcopy(clean)
        t["events"][-1]["body"] = value
        invented("malformed_body", t)
    for key, value in (("status",marker), ("status",0), ("expiresAt",100), ("error",False),
                       ("error",[]), ("errorMessage",0), ("errorMessage",marker),
                       ("errorCode",0), ("slippageBps",74.0), ("priceImpact",False)):
        t = deepcopy(clean)
        e = t["events"][-1]
        msg = json.loads(e["body"])
        msg[key] = value
        e["body"] = json.dumps(msg, separators=(",",":")).encode()
        invented("unsupported_fields", t)
    probe("original", clean, first_pin, clean_expected=True)
    return {"cases":sum(groups.values()), "by_group":dict(groups),
            "legacy_kept_with_body_withheld":old_only, "official_credit":0, "live_authority":False,
            "limit":"A self-issued pin can bind a new example. It cannot authenticate a captured observation."}
