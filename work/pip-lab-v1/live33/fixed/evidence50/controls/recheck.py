"""Exercise the supplied preview reader on synthetic event prefixes."""
from copy import deepcopy


def proof(assess, example):
    checks = 0
    gaps = []

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def read(case):
        before = deepcopy(case)
        result = assess(case)
        require(case == before, "input changed")
        require(result["market"] == [1, 4] and result["fresh_sales"] == [0, 100]
                and result["credit_added"] == result["verified_trades"] == 0, "credit")
        require(all(result[k] is False for k in (
            "ordinary_request_authorized", "alternate_after_refusal", "archived_pair_compatible",
            "independently_confirmed", "live_authority")), "unearned authority")
        return result

    def expect(case, state, reason, observed):
        result = read(case)
        require((result["state"], result["first_stop"], result["observed_legs"])
                == (state, reason, observed), reason)
        require(result["diagnostic_pair"] is (observed == 2), "diagnostic pair")
        return result

    def prefix(case, expected, label):
        result = read(case)
        if any(result[k] != expected[k] for k in ("state", "first_stop", "observed_legs")):
            gaps.append({"case": label, "expected": expected["first_stop"],
                         "observed": result["first_stop"]})

    expect(example(), "hold", "original_review_required", 2)
    for selection, state, reason in (("ordinary", "outside", "no_fixed_selection"),
                                     ("refused", "stop", "preflight_refused")):
        case = dict(example(), selection=selection)
        before = expect(case, state, reason, 0)
        del case["cost"]
        prefix(case, before, selection + "_without_cost")

    for index, name in enumerate(("entry", "sale")):
        case = example()
        case["legs"] = case["legs"][:index]
        expect(case, "hold", name + "_missing", index)
        for missing_key in (False, True):
            incomplete = example()
            leg = incomplete["legs"][index]
            if missing_key:
                del leg["status"]
            else:
                leg["status"] = None
            result = read(incomplete)
            require(result["state"] == "hold" and result["observed_legs"] == index
                    and not result["diagnostic_pair"], "missing status treated as observed")
        case = example()
        case["legs"][index]["status"] = "refused"
        prior = expect(case, "stop", name + "_refused", index)
        for source in ("build", "order"):
            extra = deepcopy(case)
            extra["legs"].extend(dict(leg, source=source) for leg in example()["legs"])
            prefix(extra, prior, name + "_then_" + source)
        no_minimum = deepcopy(case)
        del no_minimum["legs"][index]["minimum"]
        prefix(no_minimum, prior, name + "_refused_without_minimum")
        del case["cost"]
        prefix(case, prior, name + "_refused_without_cost")

    mixed = example()
    mixed["legs"][1]["source"] = "order"
    expect(mixed, "stop", "sale_method_changed", 1)
    expect(dict(example(), timing_verified=False), "hold", "pair_timing_unproved", 0)
    expect(dict(example(), macro=None), "hold", "risk_unconfirmed", 2)
    veto = dict(example(), macro="no", no_veto=False)
    risk = expect(veto, "stop", "risk_rejection", 2)
    prefix(dict(veto, cost="failed", review="approved"), risk, "veto_then_claim")
    del veto["review"]
    prefix(veto, risk, "veto_without_review")
    expect(dict(example(), review="approved", cost="verified"), "hold", "untrusted_claim", 2)
    costs = dict(example(), cost="failed")
    failed = expect(costs, "stop", "cost_rejection", 2)
    prefix(dict(costs, review="approved"), failed, "failed_cost_then_claim")
    del costs["review"]
    prefix(costs, failed, "failed_cost_without_review")
    return {
        "checks": checks,
        "gaps": gaps,
        "decision": "No case supplied credit, authority or an alternate request. Inspect first-stop gaps separately.",
        "disproof": "Missing later fields can obscure a known earlier refusal when whole-record validation takes precedence.",
        "next_test": "Require identical first stops with and without unavailable downstream evidence.",
        "scope": "Synthetic fixed previews only. The reader cannot authenticate events entirely omitted by the caller.",
    }
