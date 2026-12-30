"""Separate one admission per preliminary tier from universal feasibility."""


def proof():
    # A means independently evidenced native admission on the original request.
    # R means documented refusal. An unproved or mixed admission is '?'.
    def tier(records):
        if len(records) != 3:
            raise ValueError("freeze exactly three slots")
        if "A" in records:
            return "covered"
        return "negative" if records == "RRR" else "unknown"

    cases = [
        ("one_refusal", ("RAA", "AAA", "AAA"), "covered", True),
        ("one_each", ("ARR", "RAR", "RRA"), "covered", True),
        ("late_or_lost_exit", ("ARR", "RAR", "RRA"), "covered", False),
        ("missing_third", ("ARR", "RAR", "RR?"), "unknown", False),
        ("three_refusals", ("AAA", "AAA", "RRR"), "negative", True),
        ("open_other_slot", ("A?R", "RAR", "RRA"), "covered", False),
    ]
    tests = {}
    for label, slots, expected, reconciled in cases:
        states = list(map(tier, slots))
        outcome = ("negative" if "negative" in states else
                   "covered" if states == ["covered"]*3 else "unknown")
        if outcome != expected:
            raise AssertionError(label)
        tests[label] = dict(coverage=outcome, refusals=[s.count("R") for s in slots],
                            financial_evidence_complete=reconciled)
    if tests["one_each"]["coverage"] != tests["late_or_lost_exit"]["coverage"]:
        raise AssertionError("post-entry evidence changed admission")
    return dict(synthetic=True, checks=len(tests), cases=tests,
                decision="Report admission and settlement separately. Never pool balances or infer profits.",
                disproof="One refusal still permits one admission in each tier. Three original refusals in any single tier disprove that narrower claim. Two refusals and one missing result leave that tier unresolved.",
                next_test="Require original native admission evidence per tier. Withhold after-cost comparisons while any required exit, timing or charge is unresolved.",
                credit_added=0, verified_trades=0, live_authority=False)
