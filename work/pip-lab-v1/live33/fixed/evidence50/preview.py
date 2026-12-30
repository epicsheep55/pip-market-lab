"""Fictional reference preview only. Consumes no app data, issues no requests."""
from hashlib import sha256
from json import loads
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIVE = HERE.parents[1]
BASE = LIVE/"evidence50/Result.json"
if sha256(BASE.read_bytes()).hexdigest()!="b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6":
    raise ValueError("Archived PIP-332 criteria changed")
SCORE = loads(BASE.read_bytes())["score"]


def example():
    """Schematic counterexample, not a price, route or assertion of attainability."""
    shared=dict(source="build",bps=75,cycle=1,slot=1,profile_units=500000,status="observed",
                identity_matched=True,valid_at_review=True,route_supported=True)
    return dict(mode="synthetic",selection="fixed_build",cycle=1,slot=1,
                legs=[dict(shared,side="entry",receipt=1,units=500000,minimum=993),
                      dict(shared,side="sale",receipt=2,units=993,minimum=515000)],
                timing_verified=True,market_fresh=True,migration="yes",rug="yes",
                macro="yes",no_veto=True,review="unretained",cost="unreviewed")


def verdict(state,reason,observations=0):
    return dict(state=state,first_stop=reason,observed_legs=observations,
                diagnostic_pair=observations==2,ordinary_request_authorized=False,
                alternate_after_refusal=False,archived_pair_compatible=False,
                independently_confirmed=False,market=SCORE[0].copy(),fresh_sales=SCORE[3].copy(),
                credit_added=0,verified_trades=0,live_authority=False)


def pos(x):
    return type(x) is int and 0<x<2**64


def assess(case):
    """Test a normalized hypothetical prefix. No component issues an eligibility grant."""
    sample=example()
    if type(case) is not dict or set(case)!=set(sample) or case["mode"]!="synthetic":
        return verdict("hold","unrecognized_input")
    selected=case["selection"]
    if selected=="ordinary":
        return verdict("outside","no_fixed_selection")
    if selected=="refused":
        return verdict("stop","preflight_refused")
    if selected!="fixed_build" or not pos(case["cycle"]) or not pos(case["slot"]):
        return verdict("hold","preflight_not_proved")
    legs=case["legs"]
    if type(legs) is not list:
        return verdict("hold","invalid_record")

    for i,side in enumerate(("entry","sale")):
        if i>=len(legs):
            return verdict("hold",side+"_missing",i)
        leg=legs[i]
        if type(leg) is not dict or set(leg)!=set(sample["legs"][i]):
            return verdict("hold",side+"_incomplete",i)
        if leg["side"]!=side or leg["source"]!="build" or type(leg["bps"]) is not int or leg["bps"]!=75:
            return verdict("stop",side+"_method_changed",i)
        if leg["status"] in ("refused","expired","invalid"):
            return verdict("stop",side+"_"+leg["status"],i)
        if leg["status"]!="observed":
            return verdict("hold",side+"_not_confirmed",i)
        if (not pos(leg["slot"]) or not pos(leg["cycle"]) or leg["slot"]!=case["slot"] or
                leg["cycle"]!=case["cycle"] or not pos(leg["receipt"]) or
                leg["identity_matched"] is not True or (i and leg["receipt"]==legs[0]["receipt"])):
            return verdict("stop",side+"_binding",i)
        required=500000 if not i else legs[0]["minimum"]
        if (not pos(leg["profile_units"]) or leg["profile_units"]!=500000 or
                not pos(leg["units"]) or leg["units"]!=required or not pos(leg["minimum"])):
            return verdict("stop",side+"_quantity",i)
        if leg["valid_at_review"] is not True or leg["route_supported"] is not True:
            return verdict("stop",side+"_unsupported_or_expired",i)
    if len(legs)!=2:
        return verdict("stop","extra_attempt")
    if case["timing_verified"] is not True:
        return verdict("hold","pair_timing_unproved")
    votes=[case[x] for x in ("migration","rug","macro")]
    if case["no_veto"] is False or "no" in votes:
        return verdict("stop","risk_rejection",2)
    if case["market_fresh"] is not True:
        return verdict("stop","market_not_current",2)
    if case["no_veto"] is not True or any(v!="yes" for v in votes):
        return verdict("hold","risk_unconfirmed",2)
    if case["cost"]=="failed":
        return verdict("stop","cost_rejection",2)
    if case["review"]!="unretained" or case["cost"]!="unreviewed":
        return verdict("hold","untrusted_claim",2)
    return verdict("hold","original_review_required",2)
