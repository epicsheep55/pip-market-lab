"""Retain the initial stale-field counterexample and test the revised extractor."""

import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def check():
    b = runpy.run_path(str(HERE / "bound.py"))
    d = runpy.run_path(str(HERE.parent / "diagnostic.py"))
    fixture, require, extract = b["fixture"], b["require"], d["extract"]
    residuals = dict(quote_full=True, quote_at=100, exit_quote_at=101, entry_quote_raw=500000,
                     tokens_quote_raw=17, return_quote_raw=9, quote_pool="synthetic_b",
                     quote_mint_in_scope="synthetic_a", impact_pct=0, quote_usdc_price=1,
                     status_quote_at=100, status_exit_quote_at=101)
    rejected = incomplete_age_accepted = 0
    for source in ("order", "build"):
        for side in ("entry", "exit"):
            s, legs = fixture(source, side, "header_invalid", "stale or invalid response")
            require(extract(s, legs)["result"] == "stale_or_invalid", "valid refusal lost")
            # Prior extractor returned stale_or_invalid for this contradictory refusal.
            failed = dict(s, quote_full=True, quote_at=100, exit_quote_at=101)
            require(extract(failed, legs) == d["invalid"](), "original counterexample survived")
            for key, value in residuals.items():
                require(extract(dict(s, **{key: value}), legs) == d["invalid"](), "residual accepted")
                rejected += 1
        for phase in ("request", "route"):
            partial, one = fixture(source, "entry", phase, "stale or invalid response")
            bad = dict(partial, quote_status="Entry quote expired or missing", quote_full=True,
                       quote_at=100, exit_quote_at=101)
            incomplete_age_accepted += extract(bad, one) != d["invalid"]()
        legs[-1].update(phase="accepted", minimum=9)
        aged = dict(s, quote_status="Entry quote expired or missing", quote_full=True,
                    quote_at=100, exit_quote_at=102, quote_pool=s["pool"], quote_mint_in_scope=s["asset"],
                    entry_quote_raw=500000, tokens_quote_raw=17, return_quote_raw=9,
                    review_at=160.001, published_at=161, observed_at=162)
        result = extract(aged, legs)
        require(result["result"] == "expired" and result["leg"] == "entry"
                and not result["pair_fresh_at_review"], "aged evidence lost")
        for edit in (dict(review_at=160), dict(quote_full=False), dict(quote_at=None),
                     dict(quote_status="Exit quote expired or missing"), dict(tokens_quote_raw=18)):
            require(extract(dict(aged, **edit), legs) == d["invalid"](), "invalid aging evidence")
        boundary = dict(aged, review_at=160, quote_coverage=True, quote_status="Two-way quote checked",
                        status_quote_at=100, status_exit_quote_at=102)
        valid = extract(boundary, legs)
        require(valid["pair_fresh_at_review"] and not valid["fresh_at_observation"], "age boundary")
    return {"original_failure_rejected": 4, "individual_residuals_rejected": rejected,
            "clean_refusals": 4, "aged_preserved": 2, "age_contradictions_rejected": 10,
            "fresh_at_review_only": 2, "incomplete_age_accepted": incomplete_age_accepted}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
