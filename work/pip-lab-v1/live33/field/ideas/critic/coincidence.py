"""Synthetic same-pool reviews. The receipt reports no complete pairs.

A review with a full reverse quote and a separate review with no other blocker
cannot jointly establish a fee-only difference. A future observation needs
both on one independently verified review. Opaque identifiers and upstream
attestations are inputs to this check, so it cannot establish their authenticity.
"""

from copy import deepcopy
import json
from pathlib import Path
import runpy


def challenge(assess, sample):
    blocked = sample()
    blocked["other_clear"] = False
    clear = sample()
    clear["review"] = 2
    for section in ("price", "entry", "reverse"):
        clear[section]["review"] = 2
    clear["reverse"]["minimum"] = 491000

    incomplete = deepcopy(clear)
    incomplete["reverse"] = None
    incomplete["upstream_verified"] = False
    # Even a mistaken positive upstream flag must not join across review IDs.
    borrowed = dict(clear, reverse=deepcopy(blocked["reverse"]))
    unknown_risk = dict(clear, other_clear=None)
    observed = {
        "complete_but_blocked": assess(blocked),
        "clear_but_no_reverse": assess(incomplete),
        "same_pool_borrowed_reverse": assess(borrowed),
        "complete_but_risk_unknown": assess(unknown_risk),
        "complete_clear_same_review": assess(clear),
    }
    expected = {
        "complete_but_blocked": "independent_blocker",
        "clear_but_no_reverse": "unknown",
        "same_pool_borrowed_reverse": "unknown",
        "complete_but_risk_unknown": "unknown",
        "complete_clear_same_review": "robust_difference",
    }
    if observed != expected:
        raise AssertionError((observed, expected))
    return {"synthetic": True, "results": observed,
            "limit": "Only evidence on one independently verified review can distinguish a fee-only discrepancy. The checker cannot authenticate IDs or attestations."}


def result():
    paper = runpy.run_path(str(Path(__file__).resolve().parents[1] / "paper.py"))
    return challenge(paper["assess"], paper["sample"])


def verify():
    actual = result()
    saved = json.loads(Path(__file__).with_name("Coincidence.json").read_text(encoding="utf-8"))
    if saved != actual:
        raise AssertionError("Saved same-review result differs")
    return actual


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
