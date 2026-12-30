"""PIP-465. No-I/O display proposal for an existing public reference observation.

The caller supplies a trusted, already classified historical observation. This
function cannot authenticate it and neither creates nor requests market data.
There is no time-to-live claim, no shared state and no candidate output.
"""
from datetime import datetime
from itertools import product
import re


KEYS = {"purpose", "fixed_pair", "result", "at_utc"}
RESULTS = ("responded", "refused", "timeout")


def project(no_demand, receipt):
    if no_demand is not True or type(receipt) is not dict or receipt.keys() != KEYS:
        return ""
    if any(type(key) is not str for key in receipt):
        return ""
    if any(type(receipt[k]) is not str for k in ("purpose", "result", "at_utc")):
        return ""
    if receipt["purpose"] != "public_reference" or receipt["fixed_pair"] is not True:
        return ""
    outcome = receipt["result"]
    stamp = receipt["at_utc"]
    if outcome not in RESULTS or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp):
        return ""
    try:
        datetime.fromisoformat(stamp)
    except ValueError:
        return ""
    return f"Public reference only · {outcome} at {stamp}"


def check(demand):
    # Exhaust the first-stop patterns of a synthetic three-review batch.
    sample = demand["safety_sample"]()
    safety = sample[0]["quote_status"]
    labels = (safety, "Quote skipped · no verified recent independent sale",
              "entry on cooldown", "verified", "exit quote timed out", "")
    observation = {"purpose": "public_reference", "fixed_pair": True,
                   "result": "responded", "at_utc": "2026-12-30T02:25:00Z"}
    total = shown = 0
    for states in product(labels, repeat=3):
        rows = [dict(row, quote_status=state) for row, state in zip(sample, states, strict=True)]
        before = [r.copy() for r in rows]
        no_demand = demand["should_consider_reference"](
            rows, expected_count=3, watching=True, market=True, mode="live")
        assert no_demand is all(state == safety for state in states)
        for result in (*RESULTS, "invalid"):
            receipt = {**observation, "result": result}
            text = project(no_demand, receipt)
            expected = (f"Public reference only · {result} at {observation['at_utc']}"
                        if no_demand and result in RESULTS else "")
            assert text == expected and rows == before
            total += 1
            shown += bool(text)
    assert total == 864 and shown == 3
    # The projection carries no per-market price, eligibility, or vote data.
    assert project(True, None) == ""
    return {"fictional_combinations": total, "display_only_labels": shown,
            "new_provider_requests": 0, "changed_reviews": 0, "active_quote_credit": 0}
