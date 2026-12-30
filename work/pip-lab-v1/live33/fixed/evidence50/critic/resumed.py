"""Synthetic prefix tests. Retain the first diagnostic contrast for comparison."""
from copy import deepcopy
from json import dumps


# Observed on the first revision, using example() plus credit_added=1. A new
# risk outcome changed whether the same malformed packet showed two legs.
FIRST_CONTRAST = {
    "extra_only": ["unrecognized_input", 0, False, 0],
    "extra_and_macro_no": ["risk_rejection", 2, True, 0],
}


def proof(assess, example):
    evidence, failures = {}, []
    locked = dict(ordinary_request_authorized=False, alternate_after_refusal=False,
                  independently_confirmed=False, archived_pair_compatible=False,
                  market=[1, 4], fresh_sales=[0, 100], verified_trades=0,
                  credit_added=0, live_authority=False)

    def inspect(name, case, state, reason, permitted):
        if name in evidence:
            raise AssertionError(name)
        try:
            result = assess(deepcopy(case))
            n = result["observed_legs"]
            evidence[name] = [result["first_stop"], n, result["diagnostic_pair"],
                              result["credit_added"]]
            target = dict(locked, state=state, first_stop=reason, diagnostic_pair=n == 2)
            actual = {k: result[k] for k in target}
            if (type(n) is not int or n not in permitted or
                    dumps(actual, sort_keys=True) != dumps(target, sort_keys=True)):
                failures.append(dict(name=name, actual=actual, expected=target,
                                     observed=n, allowed=permitted))
        except Exception as exc:
            evidence[name] = None
            failures.append(dict(name=name, error=type(exc).__name__))

    # A refused request has no response body. Everything after it is untrusted.
    for i, side in enumerate(("entry", "sale")):
        base = deepcopy(example())
        request = {k: base["legs"][i][k] for k in
                   ("side", "source", "bps", "cycle", "slot", "profile_units", "units")}
        retry = dict(base["legs"][i], source="order", bps=74)
        base["legs"] = base["legs"][:i] + [dict(request, status="refused")]
        inspect(side+"_alone", base, "stop", side+"_refused", [i])
        claimed = dict(base, review="independently_confirmed", cost="cleared")
        inspect(side+"_self_review", claimed, "stop", side+"_refused", [i])
        claimed["legs"] = base["legs"] + [retry]
        inspect(side+"_other_endpoint_retry", claimed, "stop", side+"_refused", [i])
        if i == 0:
            claimed["legs"] = base["legs"] + [dict(example()["legs"][1], source="order", bps=74)]
            inspect("refused_buy_then_order_sale", claimed, "stop", "entry_refused", [0])

    order = deepcopy(example())
    for leg in order["legs"]:
        leg.update(source="order", bps=74)
    inspect("order_pair", order, "stop", "entry_method_changed", [0])
    renamed = deepcopy(order)
    for leg in renamed["legs"]:
        leg.update(source="build", bps=75)
    if renamed != example():
        raise AssertionError("Both source labels and tolerances should be restored")
    inspect("fully_rewritten", renamed, "hold", "original_review_required", [2])
    inspect("claimed_reviewer", dict(renamed, review={"retained": True}),
            "hold", "untrusted_claim", [2])
    for i, side in enumerate(("entry", "sale")):
        altered = deepcopy(renamed)
        altered["legs"][i]["independent"] = True
        inspect(side+"_extra_key", altered, "hold", side+"_incomplete", [i])

    # Check refusal and authority independently from the diagnostic display.
    invalid = dict(renamed, credit_added=1)
    inspect("extra_only", invalid, "hold", "unrecognized_input", [0])
    inspect("extra_and_preflight_refused", invalid | dict(selection="refused"),
            "stop", "preflight_refused", [0])
    refused = deepcopy(invalid)
    refused["legs"][1]["status"] = "refused"
    inspect("extra_and_sale_refused", refused, "stop", "sale_refused", [0, 1])
    for name, patch, state, reason in (
        ("extra_and_macro_no", dict(macro="no"), "stop", "risk_rejection"),
        ("extra_and_vote_unknown", dict(macro=None), "hold", "risk_unconfirmed"),
        ("extra_and_market_expired", dict(market_fresh=False), "stop", "market_not_current"),
        ("extra_and_cost_failure", dict(cost="failed"), "stop", "cost_rejection"),
    ):
        inspect(name, invalid | patch, state, reason, [0, 2])
    visible = [name for name, data in evidence.items()
               if name.startswith("extra_") and data and data[2] is True]
    gaps = [name for name, data in evidence.items()
            if name.startswith("extra_") and data and data[1] != 0]
    failed = set(gaps) | {failure["name"] for failure in failures}
    return dict(checks=len(evidence), passed=len(evidence)-len(failed), failed=len(failed),
                gaps=gaps,
                first_failure=failures[0] if failures else None, first_contrast=deepcopy(FIRST_CONTRAST),
                malformed_with_diagnostic=visible, observations=evidence,
                decision="Investigate failed checks." if failures else
                         "Malformed inputs show different diagnostic counts." if gaps else
                         "No tested malformed packet displayed a pair.",
                disproof="Matching rewritten sources and requests do not authenticate where the legs came from.",
                next_test="Keep the first refusal while checking whether unsupported fields can change the displayed count.",
                synthetic=True)
