"""Compare selected frozen labels, then challenge the handoff with fiction only."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
BASELINE = "live33/validation/Baseline.json"
SOURCES = {BASELINE: "8c0d7e822be85e75f15b1952944b630ae05b313b720e7bc01aacd8d16d480bb5"}


def proof():
    checks = 0

    def check(ok, name):
        nonlocal checks
        if not ok:
            raise ValueError(name)
        checks += 1

    raw = (HERE.parents[2] / BASELINE).read_bytes()
    check(sha256(raw).hexdigest() == SOURCES[BASELINE], "pre-change baseline")
    baseline = json.loads(raw)
    rows = baseline["cases"]
    check(baseline["input"] == "synthetic only" and len(rows) == 21, "baseline scope")
    collisions = [
        ["no_candidates", "status_too_old"],
        ["all_skipped", "deferred", "entry_refused", "exit_timed_out"],
        ["reference_covered", "expired_legs_recent_review", "older_cycle_and_refusal"],
        ["twelve_voters_risk_outage", "worker_fault"],
    ]
    for group in collisions:
        for other in group[1:]:
            check(rows[group[0]] == rows[other], "different saved observations " + other)
    check(rows["coverage_with_risk_outage"]["jupiter_recent_quotes"] is True
          and rows["coverage_with_risk_outage"]["recent_market_batch"] is False,
          "coverage can coexist with an outage")

    # No archived booleans are passed to assess. These are additional facts
    # supplied explicitly to a fictional case, not inferred from a status.
    assess = run_path(str(HERE.parent / "acceptance.py"))["assess"]
    fixture = run_path(str(HERE.parent / "fiction.py"))["inputs"]()
    effects = {}

    def example(label, expected, *, demand="required", response="usable",
                providers="fresh", expire=False, earlier=False):
        case = deepcopy(fixture)
        case.update(demand=demand, response=response, providers=providers, earlier_pair=earlier,
                    pair_review=response == "usable", cost_review=False, paper=None)
        receipt = case["receipt"]
        receipt["costs"] = None
        if response != "usable":
            receipt["pair"] = None
        if expire:
            receipt["pair"]["sale"]["expiry"] = receipt["review"]
        result = assess(case)
        outcome = result["stage"], result["quote_state"], result["reason"]
        check(outcome == expected, label + " " + str(outcome))
        check(result["close_state"] == "withheld" and result["diagnostic_only"]
              and not result["actual_source_authenticated"] and not result["live_authority"]
              and result["verified_trades"] == result["credit_added"] == 0, label + " credit")
        effects[label] = dict(stage=outcome[0], quote=outcome[1], reason=outcome[2])

    example("unknown_demand", (1, "demand_unknown", "demand_unknown"),
            demand="unknown", response="not_requested")
    example("confirmed_none", (1, "not_needed", "not_needed"), demand="none", response="not_requested")
    example("skipped", (2, "required_but_skipped", "pair_not_confirmed"), response="skipped")
    example("refused", (2, "rejected", "pair_not_confirmed"), response="rejected")
    example("timeout", (2, "timeout", "pair_not_confirmed"), response="timeout")
    example("prior_success_current_refusal", (2, "rejected", "pair_not_confirmed"),
            response="rejected", earlier=True)
    example("expired_at_review", (2, "time_invalid", "pair_not_confirmed"), expire=True)
    example("covered", (3, "paired", "cost_not_confirmed"))
    example("covered_with_outage", (1, "paired", "provider_outage"), providers="outage")
    return {
        "checks": checks,
        "decision": "Identical archived flags cannot distinguish demand, refusal, timeout or expired legs. Keep request evidence and risk availability separate.",
        "collisions": collisions,
        "fictional_effects": effects,
        "disproof": "An earlier pair cannot replace a refusal. A usable pair cannot overcome a provider outage.",
        "next_test": "Require separate evidence of demand, request outcome, both expiries and current risk availability before explaining a status.",
        "limits": "Selected archived synthetic labels only. Demand, source freshness, reviewed market, response, receipt timing and outage are supplemental fictional assumptions. Costs and paper records are withheld. No present health or market claim.",
    }
