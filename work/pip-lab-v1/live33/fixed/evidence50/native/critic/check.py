"""Invented facts only. No quoting, admission, price model or balances."""


def proof():
    # One invented 60-cent target happened to have that same post-reserve
    # request. Its headline gross difference is intentionally positive.
    original = dict(request=600000, gross=600001, source="native", first_known=True,
                    event="pair", clocks=True, minimum_lot=93, reverse_input=93,
                    costs=True, retained=True)
    trials = {
        "same_size_other_source": (dict(source="reference Build"), "source"),
        "clock_absent": (dict(clocks=False), "timing"),
        "off_by_one": (dict(reverse_input=92), "lot"),
        "only_a_template": (dict(retained=False), "original"),
        "unseen_prior_screen": (dict(first_known=False), "order"),
        "fees_unknown": (dict(costs=False), "cost"),
    }
    findings = {}
    for label, (edit, expected) in trials.items():
        case = original | edit
        if case["request"] != 600000 or case["gross"] <= case["request"]:
            raise AssertionError("headline changed")
        omissions = [name for name, present in (
            ("source", case["source"] == "native"), ("timing", case["clocks"]),
            ("lot", case["minimum_lot"] == case["reverse_input"]),
            ("original", case["retained"]), ("order", case["first_known"]),
            ("cost", case["costs"])) if not present]
        if omissions != [expected]:
            raise AssertionError(label)
        findings[label] = {
            "cost": "withhold after-cost comparison",
            "order": "first position unresolved",
        }.get(expected, "native pair unproved")

    # Separate hypothetical original assignments. A refusal cannot be
    # repaired with a later preview. Missing is not an observed refusal.
    assigned = [[40, "refused"], [60, "missing"]]
    denominator = {str(size): [sum(t == size and status == "verified_pair" for t, status in assigned),
                               sum(t == size for t, _ in assigned)] for size in (40, 60)}
    if denominator != {"40": [0, 1], "60": [0, 1]}:
        raise AssertionError("assignment lost")
    return dict(scope="Fictional BALANCE-native depth checks only", synthetic=True,
                checks=len(findings)+1, counterexamples=findings,
                assignments=assigned, hypothetical_availability=denominator,
                decision="Keep original refusals and absent results separate. Neither erases a known assignment.",
                disproof="A 600000-unit reference request with a 600001-unit gross minimum has positive arithmetic but cannot prove a BALANCE-native pair at the same amount.",
                next_test="Bind both retained legs to the original profile and post-reserve request, verify timestamps and the exact minimum lot, then check costs separately. A missing earlier screen leaves priority unknown.",
                credit_added=0, verified_trades=0, live_authority=False)
