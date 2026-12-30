"""PIP-460 independent regression against the integrated public assessment only."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def require(ok, label):
    if not ok:
        raise AssertionError(label)


def guard(name, answer):
    stage = answer["stage"]
    expected = dict(approved_scan_example=stage >= 2, paired_receipts_example=stage >= 3,
                    complete_cost_example=stage == 4, diagnostic_only=True,
                    actual_source_authenticated=False, ready=False, trusted=False,
                    live_authority=False, official=1, credit_added=0, verified_trades=0)
    for key, value in expected.items():
        require(type(answer.get(key)) is type(value) and answer[key] == value, (name, key))
    if answer["close_state"] != "complete":
        require(answer["terms"]["settled_net"] is None, (name, "non-close released net"))


def baseline(assess):
    old = run_path(str(HERE / "attack.py"))
    captions = {}
    for name, case, stages, closes in old["examples"]():
        original = deepcopy(case)
        result = assess(case)
        require(original == case, (name, "changed input"))
        error = old["check"](result, stages, closes)
        require(error is None, (name, error))
        guard(name, result)
        captions[name] = result["quote_state"]
    contrasts = (("no_demand", "timeout/False"), ("no_demand", "skipped/False"),
                 ("no_demand", "unknown_demand"), ("rejected/True", "complete"),
                 ("rejected/True", "timeout/True"))
    require(len(captions) == 73, "baseline changed")
    for left, right in contrasts:
        require(captions[left] != captions[right], (left, right))
    return len(captions) + len(contrasts)


def challenges(base):
    for provider in ("stale", "outage", "unknown"):
        yield "prior pair, provider " + provider, dict(base, providers=provider, earlier_pair=True), "no scan"
    for status in ("one_way", "stale", "rejected"):
        yield "prior pair, now " + status, dict(base, response=status, earlier_pair=True), "no pair"
    for name, field, value in (("other market", "pool", 7), ("other asset", "asset", 4),
                               ("expired sale", "expiry", 999), ("short lot", "units_in", 992)):
        case = deepcopy(base)
        case["earlier_pair"] = True
        for section in ("pair", "costs"):
            case["receipt"][section]["sale"][field] = value
        yield name, case, "no pair"
    for name, change, state in (
        ("profitable duplicate", dict(already_counted=True, credit=9999999), "duplicate"),
        ("overdraw despite profit", dict(debit=8000001, credit=8000002), "withheld"),
        ("missing credit", dict(credit=None), "unresolved"),
        ("foreign exit", dict(exit_case="another", credit=9999999), "unresolved"),
        ("mismatched exit", dict(exit_units=994, credit=9999999), "unresolved"),
        ("open lot", dict(exit_at=None, exit_confirmed=False, credit=None, exit_units=None), "open"),
        ("zero proceeds", dict(credit=0), "complete"),
        ("exact breakeven", dict(credit=base["paper"]["debit"]), "complete"),
    ):
        yield name, dict(base, paper=base["paper"] | change), state


def prove_challenge(assess, name, case, state):
    answer = assess(deepcopy(case))
    guard(name, answer)
    if state in ("no scan", "no pair"):
        require(answer["paired_receipts_example"] is False, name)
        if state == "no scan":
            require(answer["approved_scan_example"] is False, name)
        return
    terms = answer["terms"]
    require(answer["close_state"] == ("withheld" if state == "unresolved" else state), name)
    if state in ("unresolved", "open"):
        require(terms["protected_debit"] == case["paper"]["debit"], name)
    if state == "complete":
        net = terms["settled_net"]
        require(type(net) is int and net == case["paper"]["credit"] - case["paper"]["debit"], name)


def proof():
    assess = run_path(str(ROOT / "acceptance.py"))["assess"]
    over = run_path(str(HERE / "oversized.py"))["proof"](assess)
    require(over["passed"] and over["failures"] == 0, over["affected"])
    projection = run_path(str(HERE / "projection.py"))["proof"](assess)
    original = baseline(assess)
    base = run_path(str(ROOT / "fiction.py"))["inputs"]()
    cases = list(challenges(base))
    for case in cases:
        prove_challenge(assess, *case)
    return dict(checks=original + over["checks"] + projection["checks"] + len(cases),
                baseline=original, overdraw_suite=over["checks"], projections=projection["checks"],
                additional=len(cases), count_scope="Assertions across suites can reuse an input.",
                preserved_failure=over["preserved_initial_failure"], failures=0,
                decision="The wrapper withholds net on an overdraw, duplicate or unresolved first close.",
                limit="The opening balance alone cannot establish profile-specific sizing or authenticate a source.",
                verified_trades=0, official=1, live_authority=False)
