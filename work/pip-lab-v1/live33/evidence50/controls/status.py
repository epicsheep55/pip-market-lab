"""Negative examples using proposed public labels. No health logic or status intake."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent


def proof():
    assess = run_path(str(HERE.parent / "acceptance.py"))["assess"]
    fixture = run_path(str(HERE.parent / "fiction.py"))["inputs"]()
    effects = {}
    checks = 0

    def example(label, explanation, evidence, expected):
        nonlocal checks
        # Labels are captions only. The candidate reader receives explicit
        # synthetic evidence and never sees a health flag or status name.
        result = assess(evidence)
        observed = result["stage"], result["quote_state"], result["reason"]
        if observed != expected:
            raise ValueError((label, observed))
        checks += 1
        if (result["paired_receipts_example"] or result["complete_cost_example"]
                or result["close_state"] != "withheld" or result["ready"]
                or result["actual_source_authenticated"] or result["live_authority"]
                or result["credit_added"] or result["verified_trades"]):
            raise ValueError(label + " supplied unsupported credit")
        checks += 1
        effects.setdefault(label, []).append(dict(
            limit=explanation, quote=result["quote_state"],
            reason=result["reason"], fictional_stage=result["stage"]))

    empty = dict(fixture, market_review=False, pair_review=False, cost_review=False,
                 receipt=None, paper=None)
    example("no_candidates", "Here a complete record confirms no demand. The provider was not tested.",
            dict(empty, demand="none", response="not_requested"),
            (1, "not_needed", "not_needed"))
    example("safety_skipped", "A safety block prevented the request. No provider failure or positive safety decision follows.",
            dict(empty, demand="unknown", response="skipped"),
            (1, "demand_unknown", "demand_unknown"))
    example("pending", "With no report, demand and outcome remain unknown.",
            dict(empty, retained=False, reviewed=False, providers="unknown",
                 demand="unknown", response="unknown"),
            (1, "demand_unknown", "unconfirmed_source"))

    expired = deepcopy(fixture)
    expired.update(paper=None, cost_review=False)
    expired["receipt"]["pair"]["buy"]["expiry"] = expired["receipt"]["review"]
    example("expired", "The separately reviewed market remains illustrative. An individual buy expired exactly at review.",
            expired, (2, "time_invalid", "pair_not_confirmed"))

    recent = dict(fixture, market_review=False, cost_review=False, paper=None)
    example("recent", "Even with a matching fictional pair, a missing market review blocks candidate approval.",
            recent, (1, "paired", "market_unreviewed"))
    example("recent", "A recent status summary cannot authenticate the underlying source.",
            dict(recent, source="summary"), (1, "unconfirmed", "unconfirmed_source"))
    return {
        "checks": checks,
        "decision": "Keep confirmed no demand, safety refusal, missing reports and expired receipts separate.",
        "disproof": "A recent label cannot supply an independent candidate review.",
        "next_test": "When judging one candidate, check its own original market review and both receipt clocks.",
        "examples": effects,
        "limits": "The last two cases use the same proposed recent label. All evidence conditions are invented. No aggregate freshness, provider availability or current candidate is assessed.",
    }
