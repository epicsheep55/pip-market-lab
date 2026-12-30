"""Independent prefix tests for fictional fixed previews. No reader imports or requests."""
from copy import deepcopy


def proof(assess, example):
    checks = 0
    cases = 0
    gaps = []

    def require(ok, name):
        nonlocal checks
        if not ok:
            raise ValueError(name)
        checks += 1

    def read(case, label):
        nonlocal cases
        before = deepcopy(case)
        result = assess(case)
        cases += 1
        require(before == case, label + " changed input")
        require(all(result[key] is False for key in (
            "ordinary_request_authorized", "alternate_after_refusal", "independently_confirmed",
            "archived_pair_compatible", "live_authority")), label + " authority")
        require(result["market"] == [1, 4] and result["fresh_sales"] == [0, 100]
                and result["verified_trades"] == result["credit_added"] == 0,
                label + " credit")
        return result

    def stopped(case, label, reason, legs):
        result = read(case, label)
        require(result["diagnostic_pair"] is False and result["observed_legs"] <= legs,
                label + " consumed a refused or alternate leg")
        if (result["state"], result["first_stop"], result["observed_legs"]) != ("stop", reason, legs):
            gaps.append(dict(case=label, expected=reason, observed=result["first_stop"]))

    def uncertain(case, label, maximum):
        result = read(case, label)
        require(result["diagnostic_pair"] is False and result["observed_legs"] <= maximum,
                label + " accepted an unproved prefix")
        if (result["state"] != "hold"
                or result["first_stop"] in ("entry_refused", "sale_refused", "preflight_refused")):
            gaps.append(dict(case=label, expected="earlier evidence unresolved",
                             observed=result["first_stop"]))

    suffix = ("timing_verified", "market_fresh", "migration", "rug", "macro",
              "no_veto", "review", "cost")
    for stage in ("preflight", "entry", "sale"):
        case = example()
        index = int(stage == "sale")
        if stage == "preflight":
            case["selection"] = "refused"
            del case["legs"]
        else:
            case["legs"] = case["legs"][:index+1]
            case["legs"][index]["status"] = "refused"
        reason = stage + "_refused"
        # Remove progressively longer suffixes, including all fields after
        # the refusal. No later vote, review or fee can supply a missing price.
        for label, keys in (("no_reviews", suffix[-2:]), ("no_ballots", suffix[2:]),
                            ("no_later_evidence", suffix)):
            partial = {k: v for k, v in case.items() if k not in keys}
            stopped(partial, stage + "_" + label, reason, index)
        if stage != "preflight":
            for key in ("receipt", "minimum", "valid_at_review", "route_supported", "identity_matched"):
                del partial["legs"][index][key]
            stopped(partial, stage + "_no_response_body", reason, index)
        # A success-looking pair must never be considered after the explicit
        # refusal, even when the remaining fields were never collected.
        for method in ("build", "order"):
            amended = deepcopy(partial)
            amended.setdefault("legs", []).extend(
                dict(leg, source=method, receipt=leg["receipt"] + 10) for leg in example()["legs"])
            stopped(amended, stage + "_truncated_then_" + method, reason, index)

    # Earlier context is not a suffix. Removing it cannot authenticate a
    # later event just because a response contains a refusal label.
    for key in ("mode", "selection", "cycle", "slot"):
        case = example()
        case["legs"][0]["status"] = "refused"
        del case[key]
        uncertain(case, "missing_" + key, 0)
    for index, side in enumerate(("entry", "sale")):
        for key in ("side", "source", "bps", "cycle", "slot", "profile_units", "units"):
            case = example()
            case["legs"][index]["status"] = "refused"
            del case["legs"][index][key]
            uncertain(case, side + "_missing_" + key, index)
        for key, value, reason in (("source", "order", "_method_changed"),
                                   ("bps", 74, "_method_changed"),
                                   ("profile_units", 820000, "_quantity"),
                                   ("units", 1, "_quantity")):
            case = example()
            case["legs"][index].update(status="refused", **{key: value})
            stopped(case, side + "_conflicting_" + key, side + reason, index)
    for key in ("status", "receipt", "minimum", "identity_matched"):
        case = example()
        del case["legs"][0][key]
        case["legs"][1]["status"] = "refused"
        uncertain(case, "unproven_entry_" + key, 0)
    case = dict(example(), macro="no", no_veto=False)
    del case["timing_verified"]
    uncertain(case, "missing_timing_before_veto", 0)

    return {
        "checks": checks, "cases": cases, "gaps": gaps,
        "decision": "Retain a known refusal even when later evidence is absent. Withhold attribution when the evidence preceding that refusal is missing.",
        "disproof": "An appended pair cannot replace a refusal, and a later sale refusal cannot prove a missing entry.",
        "next_test": "Compare the original and corrected readers on the identical synthetic prefixes.",
        "scope": "Only reported synthetic verdicts are tested. No provider calls, receipts, deployment or operational readiness are established.",
    }
