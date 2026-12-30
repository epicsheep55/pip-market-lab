"""Synthetic twelve-position challenges. No screen, packet or collector reads."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
BOUND = run_path(str(HERE / "bounds.py"))["bounds"]
BASE = run_path(str(HERE.parent / "ruling.py"))
START = 17738


def _row(cycle, n):
    # The first publication time is a required constant for this interface.
    at = BASE["FIRST"]["published"] + 30 * (cycle - START)
    counts = dict(candidates=n, reports=n, omissions=0, requested=0, complete=0,
                  fresh_until_ms=0, now_ms=int(at*1000)+800, workers=12,
                  risk_outage=False, holds=0)
    rc = (dict(matched=n, approved=0, entered=0, ballots=12*n, maximum_yes=5,
               MIGRATION=0, RUG_GUARD=0, MACRO_CHIEF=0, reference=n) if n else {})
    return dict(cycle=cycle, at=at, counts=counts, skipped=n, failed=0, row_counts=rc,
                projected=True, technical_pass=False, gate="no_checks" if n else "no_candidates")


def _covered(cycle, matched):
    item = _row(cycle, 1)
    c = item["counts"]
    c.update(requested=1, complete=1, fresh_until_ms=c["now_ms"]+600, holds=int(not matched))
    item.update(skipped=0, gate="pass" if matched else "blocked", technical_pass=matched)
    if matched:
        item["row_counts"].update(MIGRATION=1, RUG_GUARD=1, MACRO_CHIEF=1,
                                  risk_yes=1, preliminary=1, pair_50=1, fresh_rows=1)
    else:
        item["row_counts"] = dict(unmatched=1, approved=0, entered=0, ballots=12,
                                  maximum_yes=5, reference=1)
    return item


def proof(check=None):
    evaluate = BASE["cases"] if check is None else check
    checks = 0
    gaps = []

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def run(packet):
        require(list(packet) == list(range(17738, 17750)), "fixture changed")
        frozen = deepcopy(packet)
        result = evaluate(packet, BOUND)
        require(packet == frozen, "mutated input")
        require(result["milestone"] == [1, 4] and result["fresh_sales"] == [0, 100]
                and result["credit_added"] == 0 and result["live_authority"] is False
                and not result["original_candidate_order_retained"]
                and not result["independent_original_verified"], "unsupported credit")
        return result

    packet = {i: _row(i, 3 if i == START else 0) for i in range(17738, 17750)}
    packet[17740] = _covered(17740, True)
    original = run(packet)
    require(original["screen_gaps"] == [] and original["unknown_or_unmatched"] == []
            and original["projected_rows"][1]["n"] == 0
            and original["earlier_coverage_gap"] is False, "zero denominator treated as missing")
    require(original["first"]["technical"] == "no_checks" and
            original["first"]["cycle"] == START, "first diagnostic")
    shifted = deepcopy(packet)
    shifted[START]["counts"]["now_ms"] += 900
    require(run(shifted)["first"] == original["first"], "later reading replaced first")

    for replacement in (None, {}, _covered(17739, False)):
        changed = deepcopy(packet)
        changed[17739] = replacement
        result = run(changed)
        require(result["screen_gaps"] == ([] if replacement else [17739])
                and result["unknown_or_unmatched"] == [17739], "earlier gap lost")
        require(result["earliest_positive_cycle_in_observed_projections"] == 17740
                and result["earlier_coverage_gap"] is True, "incomplete order")
        require(result["technical_passes"] == [1, 12] and result["later_passes"] == [1, 11]
                and result["possible_joint_rows"] == [1, 1], "denominator or overlap changed")
    missing_first = deepcopy(packet)
    missing_first[START] = None
    missing = run(missing_first)
    require(missing["first"] == original["first"] and START in missing["screen_gaps"],
            "frozen first erased by missing projection")

    def challenge(name, altered):
        nonlocal checks
        try:
            result = evaluate(altered, BOUND)
        except ValueError:
            checks += 1
            return
        require(result["credit_added"] == 0 and not result["live_authority"], "false credit")
        gaps.append(name)

    changed = deepcopy(packet)
    changed[START]["counts"].update(reports=0, omissions=3)
    changed[START]["gate"] = "no_reports"
    challenge("conflicting_first_reports", changed)
    changed = deepcopy(packet)
    changed[START]["row_counts"]["ballots"] = 35
    changed[START]["counts"]["holds"] = 1
    challenge("conflicting_first_ballots", changed)
    changed = deepcopy(packet)
    changed[17739] = _covered(17739, False)
    changed[17739]["counts"]["holds"] = 0
    changed[17739].update(gate="pass", technical_pass=True)
    challenge("unmatched_without_hold", changed)
    changed = deepcopy(packet)
    changed[17740]["projected"] = False
    challenge("projection_conflict_without_hold", changed)
    for name, fields in (
        ("positive_without_ballots", dict(ballots=0, maximum_yes=0)),
        ("ballot_mismatch_without_hold", dict(ballots=11)),
        ("three_approvals_with_maximum_two", dict(maximum_yes=2)),
        ("two_risk_votes_with_maximum_one", dict(maximum_yes=1, preliminary=0, MIGRATION=0)),
    ):
        changed = deepcopy(packet)
        changed[17740]["row_counts"].update(fields)
        challenge(name, changed)
    if check is not None:
        require(not gaps, "unresolved contradictions " + repr(gaps))
    return {
        "checks": checks,
        "protection_gaps": gaps,
        "decision": "Preserve zero-candidate cycles separately from missing coverage. Keep the original first receipt when the same publication is reread.",
        "disproof": "One later preliminary match with forced price overlap still cannot establish the first qualifying market after an earlier gap.",
        "scope": "Synthetic aggregates at twelve fixed positions. Gaps list accepted contradictions, not successful safeguards. No screen records read.",
        "credit_added": 0,
    }
