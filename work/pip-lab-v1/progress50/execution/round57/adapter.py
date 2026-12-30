"""PIP-415. One-way translation of synthetic, already closed PIP-394 batches.

No request client, rescheduling, authentication or independent receipt issuer.
Only the two pinned offline readers are used. No input is written anywhere.
"""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def checked(folder, name, digest):
    path = HERE.parent / folder / name
    raw = path.read_bytes()
    if path.resolve() != path or sha256(raw).hexdigest() != digest:
        raise ValueError("changed dependency")
    return raw


ARCHIVE = json.loads(checked("round49", "Results.json",
    "aef6c1a80d13cbcf4183a69b83b86876bba9a2873f71e0c6b70adfb0fad239b0"))
for name in ("predicates.py", "shadow.py"):
    checked("round49", name, ARCHIVE["pins_sha256"][name])
checked("round55", "disposition.py", "52ec72667f6b5dc4d5933eafe050e73840a0c2f279bbc04292fcc126857281a1")
OLD = runpy.run_path(str(HERE.parent / "round49/shadow.py"))
NEW = runpy.run_path(str(HERE.parent / "round55/disposition.py"))
BODY = {"inputMint", "outputMint", "inAmount", "outAmount", "otherAmountThreshold",
        "slippageBps", "router", "swapMode", "priceImpact", "routePlan"}
HOP = {"bps", "percent", "swapInfo"}
SWAP = {"inputMint", "outputMint", "inAmount", "outAmount", "ammKey", "label"}
GAPS = ("no_absolute_clocks", "expiry_unreported", "no_provider_status", "no_market_and_risk_review",
        "no_observation_mapping", "no_independent_receipt")


class Missing(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Missing(reason)


def _bounded(trace):
    """Restrict this adapter to the flat, primitive closed-trace envelope."""
    if type(trace) is not dict or not all(type(k) is str for k in trace) or trace.keys() != OLD["HEADER"]:
        return False
    if type(trace["batch"]) is not str or not 0 < len(trace["batch"]) <= 64:
        return False
    for section, limit in (("candidates", 3), ("events", 7)):
        items = trace[section]
        if type(items) is not list or len(items) > limit:
            return False
        for obj in items:
            if type(obj) is not dict or len(obj) > 16:
                return False
            for k, v in obj.items():
                if type(k) is not str or len(k) > 64:
                    return False
                if type(v) is bytes:
                    if k != "body" or len(v) > 196608:
                        return False
                elif type(v) is str:
                    if len(v) > 256:
                        return False
                elif type(v) not in (int, float, bool, type(None)):
                    return False
    return True


def _points(value):
    require(type(value) in (int, Decimal), "impact_not_direct")
    x = Decimal(value)
    require(x.is_finite() and x.copy_abs() <= 1, "impact_limit")
    if not x:
        return "-0" if x.is_signed() else "0"
    require(x.adjusted() >= -62, "impact_precision")
    text = format(x, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    require(NEW["_impact"](text) == x.copy_abs(), "impact_precision")
    return text


def _body(event):
    # PIP-394 already verified directional route, amounts, HTTP 200 and split
    # consistency. Reject unsupported fields at every level of this small profile.
    q = json.loads(event["body"].decode("utf-8"), parse_float=Decimal,
                   object_pairs_hook=NEW["_unique"], parse_constant=NEW["_reject"])
    require(type(q) is dict and q.keys() <= BODY | {"priceImpactPct"}, "unsupported_metadata")
    require(BODY <= q.keys(), "missing_direct_fields")
    require(type(q["routePlan"]) is list and len(q["routePlan"]) > 0, "route_shape")
    for hop in q["routePlan"]:
        require(NEW["_shape"](hop, HOP) and NEW["_shape"](hop["swapInfo"], SWAP), "route_metadata")
    return q


def _selected(event, side):
    q = _body(event)
    raw = ("inAmount", "outAmount", "otherAmountThreshold")
    amount, expected, minimum = (NEW["_raw"](q[k]) for k in raw)
    require(None not in (amount, expected, minimum) and amount == event["raw"], "raw_quantity")
    # Keep a tighter reported tolerance only when the actual minimum also
    # satisfies the 74 bp profile. Never increase an original minimum to pass.
    require(q["slippageBps"] <= event["slip_bps"] == 74, "reported_looser")
    require(9926 * expected <= 10000 * minimum <= 10000 * expected, "below_exact_floor")
    leg = dict(side=side, requested_bps=event["slip_bps"], input_raw=q[raw[0]],
                output_raw=q[raw[1]], minimum_raw=q[raw[2]], impact_pp=_points(q["priceImpact"]),
                route_ok=True)
    return leg, q["slippageBps"]


def _row(t, c, shadow):
    who = c.get("id")
    row = dict(kept=who in shadow["kept"], body_ok=False, state="pair_incomplete", admissible=False)
    if not row["kept"]:
        return dict(row, reasons=["strict_hold" if c.get("complete") is True else "not_completed"])
    try:
        selected = (c["buy"], c["sale"])
        for i, event in enumerate(t["events"]):
            if event.get("candidate") == who and i not in selected:
                _body(event)  # Validate discarded shape only. Never substitute it.
        incoming, outgoing = (t["events"][i] for i in selected)
        b, buy_bps = _selected(incoming, "buy")
        s, sale_bps = _selected(outgoing, "sale")
        minima = shadow["minima"][who]
        require(b["input_raw"] == str(c["principal"]) == "500000", "principal")
        require(b["minimum_raw"] == s["input_raw"] == minima["token_units"] == str(c["tokens"]), "lot")
        require(s["minimum_raw"] == minima["micro_usdc"] == str(c["back"]), "return")
        # Only translate fields actually evidenced. Keep relative offsets out of
        # UTC fields, do not map HTTP 200 to provider status, and supply no receipt.
        sparse = dict(schema="future-v1", principal=c["principal"], pair_complete=c["complete"],
                      strict_pair=row["kept"], buy=b, sale=s)
        state = NEW["examine"](json.dumps(sparse, allow_nan=False).encode("utf-8"))
        require(state["state"] == "unavailable" and not state["admissible"], "unexpected_reader")
        facts = dict(impact_pp=[b["impact_pp"], s["impact_pp"]], output_raw=[b["output_raw"], s["output_raw"]],
                     requested_bps=[b["requested_bps"], s["requested_bps"]], reported_bps=[buy_bps, sale_bps],
                     http_codes=[incoming["code"], outgoing["code"]],
                     elapsed_ms=outgoing["end_ms"] - incoming["start_ms"])
        return dict(row, body_ok=True, state="provisional", checker_state=state["state"], reasons=list(GAPS), facts=facts,
                    amounts=dict(principal=b["input_raw"], units=s["input_raw"], back=s["minimum_raw"]))
    except Missing as err:
        return dict(row, reasons=[str(err)])
    except OLD["ERRORS"]:
        return dict(row, reasons=["unsupported_content"])


def adapt(trace, pin):
    """Return anonymous rows only. The caller must obtain pin outside this adapter."""
    out = dict(rows=[], calls=0, delay_ms=0, live_authority=False, admissible=False, verified_trades=0,
               official_credit=0, trusted=False)
    try:
        require(type(pin) is str and len(pin) == 64 and _bounded(trace), "invalid_batch")
        shadow = OLD["review"](trace, pin)
        require("scope" not in shadow and not shadow["unidentified"], "unbound")
        out["rows"] = [_row(trace, c, shadow) for c in trace["candidates"]]
    except OLD["ERRORS"]:
        out["reasons"] = ["unbound_or_malformed"]
    return out
