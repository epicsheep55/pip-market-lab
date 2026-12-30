"""Classify invented close evidence. Never alter cash, authorize an action or add credit."""
from pathlib import Path
from runpy import run_path


FLAGS = ("source_unseen", "eligible_rule", "independent", "already_counted",
         "entry_confirmed", "exit_confirmed", "costs_verified")
FIELDS = frozenset(FLAGS) | {
    "mode", "rule", "frozen_at", "signal_at", "profile", "case_id", "entry_at",
    "entry_units", "debit", "expected_exit_at", "exit_at", "exit_units", "credit",
    "reviewed_at", "exit_case", "rule_at_exit",
}


def _label(value):
    return type(value) is str and bool(value) and value.isprintable() and value.strip() == value


def _positive(value):
    return type(value) is int and value > 0


def assess(paper):
    """A withheld exit never releases an independently verified debit."""
    p = paper
    if type(p) is not dict or any(type(k) is not str for k in p) or p.keys() != FIELDS:
        return "withheld"
    if (any(type(p[k]) is not bool for k in FLAGS)
            or not all(p[k] for k in ("source_unseen", "eligible_rule", "independent", "costs_verified"))
            or not all(_label(p[k]) for k in ("mode", "profile", "rule", "case_id"))
            or p["mode"] != "fictional" or p["profile"] != "paper8"):
        return "withheld"
    frozen, signal, review = p["frozen_at"], p["signal_at"], p["reviewed_at"]
    if not all(map(_positive, (frozen, signal, review))) or not frozen < signal <= review:
        return "withheld"
    entry, due, exit_at = p["entry_at"], p["expected_exit_at"], p["exit_at"]
    linked = (_label(p["exit_case"]) and p["exit_case"] == p["case_id"]
              and _label(p["rule_at_exit"]) and p["rule_at_exit"] == p["rule"])
    empty_exit = (not p["exit_confirmed"] and exit_at is None and p["exit_units"] is None
                  and p["credit"] is None and not p["already_counted"]
                  and (linked or (p["exit_case"] is None and p["rule_at_exit"] is None)))
    if entry is None:
        missed = (not p["entry_confirmed"] and p["entry_units"] is None and p["debit"] is None
                  and empty_exit and (due is None or (_positive(due) and signal < due)))
        return "missed" if missed else "withheld"
    if (not p["entry_confirmed"] or not _positive(entry) or not signal < entry <= review
            or not _positive(p["entry_units"]) or not _positive(p["debit"])
            or not _positive(due) or due <= entry):
        return "withheld"
    if empty_exit:
        return "open"
    if (not linked or not p["exit_confirmed"] or not _positive(exit_at)
            or not exit_at == due <= review or not _positive(p["exit_units"])
            or p["exit_units"] != p["entry_units"]
            or type(p["credit"]) is not int or p["credit"] < 0):
        return "withheld"
    return "duplicate" if p["already_counted"] else "complete"


def proof():
    case = run_path(str(Path(__file__).resolve().parents[1] / "fiction.py"))["close_case"]()
    checks = 0

    def test(expected, candidate):
        nonlocal checks
        if assess(candidate) != expected:
            raise ValueError(f"close evidence check {checks + 1} expected {expected}")
        checks += 1

    test("complete", case)  # Includes the documented loss.
    test("complete", dict(case, entry_units=1, exit_units=1, debit=421000))
    test("complete", dict(case, expected_exit_at=1202, exit_at=1202))  # Reviewed early stop.
    test("duplicate", dict(case, already_counted=True))
    opened = dict(case, exit_at=None, exit_units=None, credit=None, exit_confirmed=False)
    missed = dict(opened, entry_at=None, entry_units=None, debit=None,
                  entry_confirmed=False, expected_exit_at=None, exit_case=None, rule_at_exit=None)
    test("open", opened)
    test("open", dict(opened, exit_case=None, rule_at_exit=None))
    test("missed", missed)
    test("withheld", dict(missed, debit=1))
    test("withheld", dict(opened, credit=1))
    test("withheld", dict(opened, already_counted=True))
    for key in FIELDS:
        test("withheld", {k: v for k, v in case.items() if k != key})
    for key in FLAGS:
        test("withheld", dict(case, **{key: int(case[key])}))
    for change in (
        dict(mode="sample"), dict(profile="screen74"), dict(source_unseen=False),
        dict(eligible_rule=False), dict(independent=False), dict(costs_verified=False),
        dict(rule_at_exit="fixed-B"), dict(exit_case="example-B"), dict(case_id=" "),
        dict(frozen_at=1200), dict(signal_at=1201), dict(entry_at=1200),
        dict(expected_exit_at=1201, exit_at=1201), dict(exit_at=98400), dict(exit_at=98402),
        dict(reviewed_at=98400), dict(exit_at=None), dict(entry_at=None),
        dict(exit_confirmed=False), dict(entry_confirmed=False), dict(exit_units=992),
        dict(entry_units=1, exit_units=1.0), dict(entry_units=True, exit_units=1),
        dict(entry_units=0, exit_units=0), dict(exit_at=98401.0), dict(expected_exit_at=98401.0),
        dict(debit=0), dict(credit=-1), dict(credit=False), dict(debit=501600.0),
        dict(preview=True), dict(exit_case="other", already_counted=True),
    ):
        test("withheld", dict(case, **change))
    test("withheld", None)
    return {
        "checks": checks,
        "decision": "A reviewed loss can qualify. Count a reused close only as duplicate.",
        "disproof": "Missing entry is a miss. Missing exit is open. A malformed exit is withheld and leaves any verified debit outstanding.",
        "next_test": "Check that a withheld exit cannot release cash or create a replacement in the shared evidence review.",
        "limits": "Fictional assertions only. The supplied rule time includes a reviewed stop. No independent check of prices, freshness beyond the supplied chronology, sizing or custody.",
    }
