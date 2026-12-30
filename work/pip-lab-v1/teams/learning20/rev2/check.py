"""Reproduce held cases and test the economic envelope on invented data only."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
from fractions import Fraction
import json
import sys

HERE = Path(__file__).resolve().parent
gate = run_path(str(HERE / "gate.py"))
first = run_path(str(HERE.parent / "gate.py"))
digest, step = gate["digest"], gate["STEP"]


def require(value, label):
    if not value:
        raise ValueError(label)


def check_case(mutate, reseal=True, use_old=False):
    p, r, expected, audit = (first if use_old else gate)["example"]()
    mutate(p, r, audit)
    if reseal:
        expected = digest(p)
        audit.update(plan_hash=expected, results_hash=digest(r))
    return gate["assess"](p, r, expected, audit)


def tests():
    p, r, expected, audit = gate["example"]()
    clean = gate["assess"](p, r, expected, audit)
    require(clean == {"state": "REVIEW_ONLY", "reasons": [], "live_authority": False}, "clean")
    held = {}

    def block(name, mutate, reason, **kw):
        actual = check_case(mutate, **kw)
        require(actual == {"state": "HOLD", "reasons": [reason], "live_authority": False},
                f"{name} gave {actual}")
        held[name] = reason

    block("edited_plan", lambda p, r, a: p.update(author="other"), "plan_changed", reseal=False)
    block("edited_score", lambda p, r, a: r[0]["stress"].update(net=1), "results_changed", reseal=False)
    block("missing_replay", lambda p, r, a: a.update(independent_replay=False), "no_replay")
    block("self_review", lambda p, r, a: a.update(reviewer=p["author"]), "self_review")
    block("padded_name", lambda p, r, a: a.update(reviewer=" researcher "), "identifier")
    block("case_alias", lambda p, r, a: a.update(reviewer="Researcher"), "identifier")
    block("mutated_revision", lambda p, r, a: r[1].update(revision=digest("last loss")), "wrong_rule")
    block("reused_control", lambda p, r, a: p.update(revision=p["unchanged"]), "same_rule")
    block("late_label", lambda p, r, a: p.update(last_label=p["frozen_at"]+1), "prior_outcome_too_late")
    block("tied_label", lambda p, r, a: p.update(last_label=p["frozen_at"]), "prior_outcome_too_late")
    block("unsettled_review", lambda p, r, a: a.update(as_of=p["windows"][1]["end"]-1), "early_review")
    block("reused_window", lambda p, r, a: p["windows"].__setitem__(1, p["windows"][0]), "reused_context")
    block("overlapping_context", lambda p, r, a: p["windows"][1].update(
          start=p["windows"][0]["end"]+gate["WEEK"]-step), "reused_context")
    block("short_clock", lambda p, r, a: p["windows"][1].update(start=2), "clock")
    block("wrong_market", lambda p, r, a: r[1]["window"].update(market="third"), "wrong_window")
    block("same_evidence", lambda p, r, a: r[1].update(evidence=r[0]["evidence"]), "same_market_or_evidence")
    block("one_window", lambda p, r, a: r.pop(), "two_windows")
    block("missing_passive", lambda p, r, a: r[1]["stress"].pop("passive"), "fields")
    block("wrong_control", lambda p, r, a: r[1].update(unchanged=digest("other")), "wrong_rule")
    block("hidden_authority", lambda p, r, a: r[1].update(trade=True), "fields")
    block("contaminated_first_example", lambda p, r, a: None, "inconsistent_passive", use_old=True)

    for label, values, reason in (
        ("negative_loss_beyond_ticket", {"passive": -9_000_000}, "passive_below_zero"),
        ("unfunded_control", {"unchanged": -9_000_000}, "unfunded_control"),
        ("improved_passive", {"passive": r[0]["standard"]["passive"]+1}, "inconsistent_passive"),
        ("unpriced_after_100", {"missing": 1}, "unresolved"),
        ("too_few_sales", {"closed": 99}, "close_count"),
        ("exceeds_available_slots", {"closed": 10000}, "close_count"),
        ("missing_control", {"unchanged": None}, "integer_required"),
        ("boolean_count", {"closed": True}, "integer_required"),
        ("float_net", {"net": 110.25}, "integer_required"),
        ("larger_balance", {"start_cash": 8000001}, "different_terms"),
        ("ticket", {"ticket_cap": 820000}, "different_terms"),
        ("commission", {"fee": 6199}, "different_terms"),
        ("slippage", {"bps": 20}, "different_terms"),
        ("loss_under_stress", {"net": -1}, "control"),
        ("cash_tie", {"net": 0}, "control"),
        ("unchanged_tie", {"unchanged": r[1]["stress"]["net"]}, "control"),
        ("passive_tie", {"net": r[1]["stress"]["passive"]}, "control"),
        ("single_win", {"best": r[1]["stress"]["net"]}, "best_trade"),
        ("impossible_mean", {"best": 1}, "best_trade"),
    ):
        block(label, lambda p, r, a: r[1]["stress"].update(values), reason)

    # Reprice a family of fixed endpoint ratios with a different arithmetic implementation.
    grid = []
    for ratio in [Fraction(i, 100) for i in range(1, 140)]:
        outcomes = {}
        for case, (bps, fee) in gate["COSTS"].items():
            outcome = int(ratio*620000*(1-Fraction(bps, 10000))**2)-620000-2*fee
            outcomes[case] = outcome
        def replace_controls(p, r, a):
            for case, value in outcomes.items():
                r[0][case]["passive"] = value
        expected_state = "REVIEW_ONLY" if all(r[0][k]["net"] > v for k, v in outcomes.items()) else "HOLD"
        actual = check_case(replace_controls)
        require(actual["state"] == expected_state and actual["live_authority"] is False, str(ratio))
        grid.append(expected_state)
    return dict(scope="Synthetic consistency fixtures, no measured returns or financial authority.",
                passing_example=clean, held_cases=held, held_count=len(held),
                passive_ratio_grid={"evaluated": len(grid), "review_only": grid.count("REVIEW_ONLY"),
                                    "held_for_control": grid.count("HOLD")},
                files={path.name: sha256(path.read_bytes()).hexdigest()
                       for path in [HERE / "Plan.md", HERE / "gate.py", Path(__file__)]},
                original_gate_sha256=sha256((HERE.parent / "gate.py").read_bytes()).hexdigest())


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    raw = (json.dumps(tests(), indent=2, sort_keys=True)+"\n").encode()
    out = HERE / "Checks.json"
    if out.exists():
        require(out.read_bytes() == raw, "conflicting checks")
    else:
        with out.open("xb") as stream:
            stream.write(raw)
    print("rev2/Checks.json", sha256(raw).hexdigest())
