"""Predictions from the written registration only. Every example is invented."""
from hashlib import sha256
from pathlib import Path


SOURCES = {
    "live33/fixed/operator/native/Registered.md":
        "05e1fba582e8b5bde12dfc87ba651f7fa0f3cb67e5ca24f5afb26c7179812c5c"
}


def proof():
    for name, pin in SOURCES.items():
        if sha256((Path(__file__).resolve().parents[5]/name).read_bytes()).hexdigest() != pin:
            raise ValueError("registration changed")
    # The controls use the same displayed size but distinct hypothetical
    # requests. None constitutes an observed market or a funded admission.
    base = dict(book="BALANCE", target=600000, request=600000, reserve="known",
                evidence80=False, room80=False, requested=74, returned=74,
                authority=False, recovery=True, restored=False)
    scenarios = {
        "Order": ({}, "recovery only"),
        "Build": (dict(requested=75, returned=75), "recovery only"),
        "reference resized": (dict(book="reference", target=750000), "wrong book"),
        "50 cent relabel": (dict(target=500000), "different request"),
        "lower native": (dict(target=400000, request=400000), "below research floor"),
        "upper unsupported": (dict(target=800000, request=800000, room80=True), "upper evidence absent"),
        "upper no room": (dict(target=800000, request=800000, evidence80=True), "no fee room"),
        "unknown setup": (dict(reserve="missing", restored=True), "costs unresolved"),
        "different return": (dict(returned=75), "disclose slippage difference"),
        "monetary route": (dict(authority=True), "reject authority"),
        "favorable fiction": (dict(restored=True), "illustrative restoration only"),
    }
    labels = {}
    for name, (patch, expected) in scenarios.items():
        s = base | patch
        # These labels test claims. No request, arithmetic or fee model.
        rules = [
            (s["authority"], "reject authority"),
            (s["book"] != "BALANCE", "wrong book"),
            (s["target"] != s["request"], "different request"),
            (s["target"] == 400000, "below research floor"),
            (s["target"] == 800000 and not s["evidence80"], "upper evidence absent"),
            (s["target"] == 800000 and not s["room80"], "no fee room"),
            (s["requested"] != s["returned"], "disclose slippage difference"),
            (s["reserve"] == "missing", "costs unresolved"),
            (s["restored"], "illustrative restoration only"),
            (s["recovery"], "recovery only"),
        ]
        labels[name] = next(label for applies, label in rules if applies)
        if labels[name] != expected:
            raise AssertionError(name)
    return dict(checks=len(labels), scope="Fictional interpretation checks against registration only",
                predictions=labels, synthetic=True, owner_observations=0, verified_trades=0,
                credit_added=0, live_authority=False,
                disproof="Two independent 60-cent method controls add zero owner observations. Even a matching request can hide a resized 75-cent reference. A 95% recovery label does not establish restored cash.",
                decision="Keep missing setup unresolved. The 40-cent case is below the research floor. The 80-cent case needs both evidence and room for fees.",
                next_test="Keep each original book and request attached to its own result. Display any returned slippage difference without judging provider execution.")
