"""Synthetic Build-only interpretation. No source intake, retry, request or credit."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path

SOURCE = Path(__file__).resolve().parent / "preview.py"
if sha256(SOURCE.read_bytes()).hexdigest() != "ccf0c1f60181860100c5344e914dfa01d9e05b09ed2ca56b5870076a7ec3955b":
    raise ValueError("Earlier model changed")
OLD = run_path(str(SOURCE))
example, out, pos = OLD["example"], OLD["verdict"], OLD["pos"]
REQUEST = {"side", "source", "bps", "cycle", "slot", "profile_units", "units"}
BODY = {"receipt", "minimum", "identity_matched", "valid_at_review", "route_supported"}
FIELDS = set(example())


def assess(case):
    """Inspect only the evidence available up to each decision, in order."""
    if type(case) is not dict or case.get("mode") != "synthetic":
        return out("hold","unrecognized_input")
    selected=case.get("selection")
    if selected=="refused":
        return out("stop","preflight_refused")
    if selected=="ordinary":
        return out("outside","no_fixed_selection")
    cycle,slot=case.get("cycle"),case.get("slot")
    if selected!="fixed_build" or not pos(cycle) or cycle>=2**53 or not pos(slot) or slot>3:
        return out("hold","preflight_not_proved")
    legs=case.get("legs")
    if type(legs) is not list:
        return out("hold","invalid_record")
    for i,side in enumerate(("entry","sale")):
        if i>=len(legs):
            return out("hold",side+"_missing",i)
        leg=legs[i]
        if type(leg) is not dict or any(leg.get(k) is None for k in REQUEST):
            return out("hold",side+"_incomplete",i)
        if (leg["side"]!=side or leg["source"]!="build" or
                type(leg["bps"]) is not int or leg["bps"]!=75):
            return out("stop",side+"_method_changed",i)
        if (not pos(leg["slot"]) or not pos(leg["cycle"]) or
                leg["slot"]!=slot or leg["cycle"]!=cycle):
            return out("stop",side+"_binding",i)
        required=500000 if i==0 else legs[0]["minimum"]
        if (not pos(leg["profile_units"]) or leg["profile_units"]!=500000 or
                not pos(leg["units"]) or leg["units"]!=required):
            return out("stop",side+"_quantity",i)
        # These outcomes terminate the original request. A rejected leg can
        # have no response body, price, receipt or subsequent sale.
        status=leg.get("status")
        if status in ("refused","invalid","expired"):
            return out("stop",side+"_"+status,i)
        if status!="observed":
            return out("hold",side+"_not_confirmed",i)
        if set(leg)!=REQUEST|BODY|{"status"} or any(leg[k] is None for k in BODY):
            return out("hold",side+"_incomplete",i)
        if (not pos(leg["receipt"]) or leg["identity_matched"] is not True
                or (i and leg["receipt"]==legs[0]["receipt"])):
            return out("stop",side+"_binding",i)
        if not pos(leg["minimum"]):
            return out("stop",side+"_quantity",i)
        if leg["valid_at_review"] is not True or leg["route_supported"] is not True:
            return out("stop",side+"_unsupported_or_expired",i)
    if len(legs)!=2:
        return out("stop","extra_attempt")
    if case.get("timing_verified") is not True:
        return out("hold","pair_timing_unproved")
    votes=[case.get(k) for k in ("migration","rug","macro")]
    if case.get("no_veto") is False or "no" in votes:
        return out("stop","risk_rejection",2)
    if case.get("market_fresh") is False:
        return out("stop","market_not_current",2)
    if case.get("market_fresh") is not True or case.get("no_veto") is not True or any(v!="yes" for v in votes):
        return out("hold","risk_unconfirmed",2)
    if case.get("cost")=="failed":
        return out("stop","cost_rejection",2)
    if set(case)-FIELDS:
        return out("hold","unrecognized_input")
    if case.get("review") not in (None,"unretained") or case.get("cost") not in (None,"unreviewed"):
        return out("hold","untrusted_claim",2)
    return out("hold","original_review_required",2)
