"""PIP-332. Synthetic event order only. No requests, evidence intake or credit path."""
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
GUIDE = "live33/evidence50/Result.json"
SOURCES = {GUIDE: "b2823e3ba95e5dbb01ebd6644c5b7a368955ea7cc0138dc04eab5758c022cbc6"}

# These tokens denote supplied outcomes, never a request or a verification.
ORDER = ("preflight_clear", "entry_observed", "same_path_sale_observed",
         "migration_rug_macro_yes_no_veto", "first_original_reviewed",
         "pair_independently_retained", "bound_costs_reviewed", "operator_confirmed")


def _prefix(events):
    accepted = []
    stop = None
    for event in events:
        if len(accepted) == len(ORDER) or event != ORDER[len(accepted)]:
            stop = event
            break
        accepted.append(event)
    return dict(first_stop=stop, accepted=accepted, diagnostic_pair=ORDER[2] in accepted,
                independent_market=ORDER[4] in accepted, independent_pair=ORDER[5] in accepted,
                credit_added=0, fresh_sales=0, live_authority=False)


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    raw = (ROOT / GUIDE).read_bytes()
    require(sha256(raw).hexdigest() == SOURCES[GUIDE], "market standard changed")
    guide = json.loads(raw)
    require(guide["score"][0] == [1, 4] and guide["score"][3] == [0, 100], "baseline")
    require("Diagnostic prices may inform Macro" in guide["ordering"][0], "no pricing cycle")
    require("independently review the original market before the pair" in guide["ordering"][1],
            "review order")
    require("operator must independently confirm" in guide["ordering"][-1], "operator required")

    first = _prefix(ORDER[:3] + ("macro_veto",) + ORDER[4:])
    require(first["diagnostic_pair"] and not first["independent_market"]
            and not first["independent_pair"] and first["first_stop"] == "macro_veto",
            "price cannot clear a veto")
    for position, failure in (
        (0, "preflight_missing"), (0, "safety_refusal"), (1, "entry_refused"),
        (2, "reverse_source_changed"), (2, "sale_refused"), (3, "migration_missing"),
        (3, "rug_veto"), (3, "macro_veto"), (4, "expired_first_match"),
        (4, "substitute_match"), (4, "pair_independently_retained"),
        (5, "self_review"), (5, "unretained_review"), (5, "bound_costs_reviewed"),
        (6, "unbound_costs"), (7, "unconfirmed"),
    ):
        failed = ORDER[:position] + (failure,)
        result = _prefix(failed)
        require(result["first_stop"] == failure and result["accepted"] == list(ORDER[:position]),
                "wrong first stop")
        require(_prefix(failed + ("alternate_endpoint",) + ORDER) == result, "replaced refusal")
        require(result["independent_market"] == (position > 4)
                and result["independent_pair"] == (position > 5), "review skipped")
    complete = _prefix(ORDER)
    require(complete["accepted"] == list(ORDER) and complete["first_stop"] is None,
            "synthetic control")
    require(complete["credit_added"] == complete["fresh_sales"] == 0
            and not complete["live_authority"], "synthetic credit")
    return {
        "checks": checks,
        "first_counterexample": first,
        "decision": "A diagnostic 50¢ pair can inform Macro. It cannot replace approval or independent review.",
        "disproof": "A veto still blocks the market after both prices. A refusal stops the preview before any further request or endpoint change.",
        "next_test": "Challenge the integrated gate with a veto after pricing and an attempted fallback after entry refusal.",
        "limits": "Only the proposed fixed diagnostic branch is exercised. Labels cannot authenticate reviewers, receipts, current prices or authority.",
    }
