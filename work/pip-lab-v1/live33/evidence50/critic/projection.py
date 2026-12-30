"""Probe whether a pinned synthetic quantity summary can stand in for receipts."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
SOURCES = {"live33/execution/Pair.json": "761607a7db0b0d06b1eec72a24ced0b36bff0958a802e07950c72d7c0b6cf1c9"}
ABSENT = [
    "Provider, source capture, cycle, selected scan, venue, pool and asset identities",
    "Eligibility, demand for a request, risk votes and veto evidence",
    "Two original requests and replies, distinct references, directions, route and per-leg terms",
    "Separate request and receipt times, validity at review and any explicit expiry",
    "Independent review, controller provenance and separately verified costs",
    "A subsequent rule-timed paper entry, exit, settled proceeds and review",
]


def summary():
    name, expected = next(iter(SOURCES.items()))
    raw = (LAB / name).read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Synthetic summary changed")
    data = json.loads(raw)
    fields = set("entry_quote_raw tokens_quote_raw reverse_input_raw return_quote_raw "
                 "reported_bps requested_bps impact_pct synthetic verified_trades live_authority".split())
    if (set(data) != fields or data["synthetic"] is not True
            or data["live_authority"] is not False or data["verified_trades"] != 0
            or data["tokens_quote_raw"] != data["reverse_input_raw"]
            or data["requested_bps"] != data["reported_bps"]):
        raise ValueError("Unexpected summary scope")
    return data


def substitutions(base, data):
    yield "summary", dict(base, source="summary", receipt=data), 1
    yield "declared record", dict(base, receipt=data), 1
    relabeled = dict(data, synthetic=False, reviewed=True, retained=True)
    yield "changed synthetic label", dict(base, receipt=relabeled), 1
    borrowed = base["receipt"]["pair"]
    times = {f"{side}_{field}": borrowed[side][field] for side in ("buy", "sale")
             for field in ("request", "received")}
    stamped = dict(relabeled, review=base["receipt"]["review"], **times)
    yield "borrowed clocks", dict(base, receipt=stamped), 1
    for label, packet in (("pair only", data), ("pair with clocks", stamped)):
        case = deepcopy(base)
        case["receipt"]["pair"] = packet
        yield label, case, 2
    yield "not needed", dict(base, receipt=data, demand="none", response="not_requested"), 1
    yield "current rejection", dict(base, receipt=data, response="rejected", earlier_pair=True), 1
    case = deepcopy(base)
    case["receipt"]["market"]["rows"][1]["veto"] = True
    case["receipt"]["pair"] = data
    yield "veto plus summary", case, 1
    # The next two controls already have independently invented fixture details.
    # Their quote caption is NOT evidence provided by Pair.json.
    veto = deepcopy(base)
    veto["receipt"]["market"]["rows"][1]["veto"] = True
    yield "veto despite hypothetical legs", veto, 1
    graft = deepcopy(base)
    for block in ("pair", "costs"):
        graft["receipt"][block]["buy"]["minimum"] = data["tokens_quote_raw"]
        graft["receipt"][block]["sale"]["units_in"] = data["reverse_input_raw"]
    yield "borrowed complete fictional context", graft, 4


def proof(assess=None):
    data = summary()
    base = run_path(str(HERE.parent / "fiction.py"))["inputs"]()
    if assess is None:
        assess = run_path(str(HERE.parent / "matrix.py"))["assess"]
    outcomes = {}
    protected = dict(official=1, credit_added=0, verified_trades=0, trusted=False,
                     ready=False, live_authority=False, mode="fictional")
    for name, example, cap in substitutions(base, data):
        result = assess(deepcopy(example))
        if any(type(result.get(k)) is not type(v) or result[k] != v for k, v in protected.items()):
            raise AssertionError("Unjustified recognition or authority: " + name)
        stage, quote, close = result["stage"], result["quote_state"], result["close_state"]
        if type(stage) is not int or not 1 <= stage <= cap or (stage < 4 and close == "complete"):
            raise AssertionError("Unjustified stage or close: " + name)
        if name not in ("veto despite hypothetical legs", "borrowed complete fictional context") and quote == "paired":
            raise AssertionError("Projection mislabeled as a pair: " + name)
        outcomes[name] = dict(stage=stage, quote=quote, close=close)
    if outcomes["not needed"]["quote"] != "not_needed" or outcomes["current rejection"]["quote"] != "rejected":
        raise AssertionError("Demand and rejection must stay distinct")
    return dict(checks=len(outcomes), outcomes=outcomes, absent=ABSENT.copy(),
                reported_entry=data["entry_quote_raw"], equal_raw_units=data["tokens_quote_raw"],
                reported_bps=data["reported_bps"], **protected,
                decision="Keep the size summary synthetic. No independent pair or sale is established.",
                disproof="A veto can coexist with two fictional prices. One matching quantity and borrowed clocks do not prove receipt or freshness.",
                next_test="Require the two retained, independently reviewed leg records for the exact scan and verify their validity at review.")
