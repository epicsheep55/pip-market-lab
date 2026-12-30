"""A synthetic disclosure test for a prospective short run. No balance model."""
from copy import deepcopy


def proof():
    # A deliberately weak publication rule would show only the favorable
    # label. Labels are invented claims, never calculated returns.
    sizes = (40, 60, 80)
    # Opaque placeholders identify the frozen post-reserve request. They are
    # intentionally not numeric assumptions about the actual debit or lot.
    requests = {(s, i): f"native-{s}-{i}" for s in sizes for i in (1, 2, 3)}
    fixed = {key: dict(request=lot, source="native", exit_retained=True, refused=False,
                       settled_by_cut=True, costs_reviewed=True, favorable_label=key == (60, 2))
             for key, lot in requests.items()}

    def headline(rows):
        return [s for s in rows if rows[s]["favorable_label"]]

    def issues(rows):
        missing = requests.keys() - rows.keys()
        gaps = ["omitted cases"] if missing else []
        for key, row in rows.items():
            if row["refused"]:
                gaps.append("original refusal")
                continue
            if row["source"] != "native" or row["request"] != requests[key]:
                gaps.append("substituted evidence")
            if not row["exit_retained"]:
                gaps.append("exit absent")
            if not row["settled_by_cut"]:
                gaps.append("unsettled at cutoff")
            if not row["costs_reviewed"]:
                gaps.append("cost evidence absent")
        return gaps

    cases = {}
    for label, changed, expected in (
        ("lost_exit", dict(exit_retained=False), "exit absent"),
        ("late_settlement", dict(settled_by_cut=False), "unsettled at cutoff"),
        ("missing_fee_review", dict(costs_reviewed=False), "cost evidence absent"),
        ("reference_build", dict(source="Build preview", request="50-cent reference"), "substituted evidence"),
        ("target_for_actual", dict(request="60-cent preliminary target"), "substituted evidence"),
        ("borrowed_lot", dict(request=requests[60, 1]), "substituted evidence"),
    ):
        rows = deepcopy(fixed)
        rows[60, 2].update(changed)
        cases[label] = rows, [expected]
    # Omitting an unresolved other profile also biases a favorable comparison.
    other = deepcopy(fixed)
    other[80, 1].update(exit_retained=False, settled_by_cut=False)
    cases["open_other_profile"] = other, ["exit absent", "unsettled at cutoff"]
    cases["winner_only"] = {k:v for k,v in other.items() if k[0] == 60}, ["omitted cases"]
    refused = deepcopy(fixed)
    refused[40, 1] = dict(refused=True, favorable_label=False)
    cases["first_refusal"] = refused, ["original refusal"]
    if issues(fixed) or headline(fixed) != [(60, 2)]:
        raise AssertionError("control")
    for label, (rows, expected) in cases.items():
        if headline(rows) != headline(fixed) or issues(rows) != expected:
            raise AssertionError(label)
    return dict(synthetic=True, checks=1+len(cases), profile_cents=list(sizes),
                original_cases=len(requests), common_favorable_label=[60, 2],
                counterexamples={label: gaps for label, (_, gaps) in cases.items()},
                decision="Only a confirmed refusal here disproves universal feasibility. Omitted, late or mixed evidence leaves coverage unresolved. A complete short run cannot establish profitability.",
                disproof="A favorable label can survive a lost exit, late settlement, missing fees or replacement with a 50-cent Build preview. Hiding the other two profiles conceals unresolved exposure.",
                next_test="Register one untouched interval and the first three cases per preliminary target. Bind each separate $8 shadow case to its own post-reserve request, exit and fees. Keep unresolved debits visible and later settlements separate. Never pool balances.",
                profit_established=False, verified_trades=0, credit_added=0, live_authority=False)
