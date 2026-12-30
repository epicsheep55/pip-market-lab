"""One fictional lot, in micro-USDC. Reports exposure only. Never post these values."""
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
_assess = run_path(str(HERE / "close.py"))["assess"]


def _entry(p):
    # Preserve a confirmed entry independently of any later exit, fee or timing
    # failure. The fixture has one reviewer and one protected case, not a ledger.
    if type(p) is not dict or any(type(k) is not str for k in p):
        return None
    for key in ("mode", "profile", "case_id", "rule"):
        v = p.get(key)
        if type(v) is not str or not v or not v.isprintable() or v != v.strip():
            return None
    if (p["mode"] != "fictional" or p["profile"] != "paper8"
            or p.get("entry_confirmed") is not True or p.get("independent") is not True):
        return None
    for key in ("frozen_at", "signal_at", "entry_at", "entry_units", "debit"):
        if type(p.get(key)) is not int or p[key] <= 0:
            return None
    return p["debit"] if p["frozen_at"] < p["signal_at"] < p["entry_at"] else None


def _report(state, protected=None, net=None):
    return dict(state=state, protected_debit=protected, settled_net=net)


def terms(paper, close_state):
    """Amounts describe the original evidence, never a second charge or release.

    A prior identical settlement is attested by an independently reviewed
    duplicate. This fixture cannot authenticate the preceding receipt itself.
    """
    assessed = _assess(paper)
    agrees = type(close_state) is str and close_state == assessed
    if assessed == "missed" and agrees:
        return _report("never_purchased", 0)
    debit = _entry(paper)
    if debit is None:
        return _report("unknown")
    if assessed == "duplicate":
        # An inconsistent caller cannot reopen a previously settled position.
        return _report("already_recorded" if agrees else "unknown")
    if assessed == "complete" and agrees:
        return _report("settled", 0, paper["credit"] - debit)
    return _report("outstanding", debit)


def proof():
    paper = run_path(str(HERE.parent / "fiction.py"))["close_case"]()
    checks = 0

    def test(p, expected, caller=None):
        nonlocal checks
        before = p.copy() if type(p) is dict else p
        result = terms(p, _assess(p) if caller is None else caller)
        if result != expected or p != before:
            raise ValueError(f"retention check {checks + 1}")
        checks += 1

    outstanding = _report("outstanding", 501600)
    unknown = _report("unknown")
    test(paper, _report("settled", 0, -15826))
    test(dict(paper, credit=501600), _report("settled", 0, 0))
    duplicate = dict(paper, already_counted=True)
    test(duplicate, _report("already_recorded"))
    test(duplicate, unknown, "complete")
    opened = dict(paper, exit_at=None, exit_units=None, credit=None, exit_confirmed=False)
    missed = dict(opened, entry_at=None, entry_units=None, debit=None, entry_confirmed=False,
                  exit_case=None, rule_at_exit=None, expected_exit_at=None)
    test(missed, _report("never_purchased", 0))
    test(missed, unknown, "complete")
    test(dict(missed, debit=501600), unknown)
    test(opened, outstanding)
    test(dict(opened, already_counted=True), outstanding, "duplicate")
    test(dict(duplicate, exit_units=992), outstanding)
    for state in ("complete", "duplicate", "missed", "withheld", False):
        test(opened, outstanding, state)
    for key in ("exit_units", "exit_at", "expected_exit_at", "rule_at_exit", "exit_case",
                "exit_confirmed", "credit", "reviewed_at", "costs_verified", "already_counted"):
        test({k: v for k, v in paper.items() if k != key}, outstanding)
    for change in (dict(exit_at=1201), dict(exit_at=98402), dict(rule_at_exit="other"),
                   dict(exit_case="other"), dict(exit_units=993.0), dict(exit_confirmed=False),
                   dict(costs_verified=False), dict(credit=True), dict(preview=True)):
        test(dict(paper, **change), outstanding, "complete")
    for change in (dict(mode="other"), dict(entry_units=True), dict(debit=501600.0),
                   dict(independent=False), dict(entry_confirmed=False), dict(case_id="")):
        test(dict(paper, **change), unknown)
    test(None, unknown)
    return {
        "checks": checks,
        "decision": "An independently confirmed entry stays protected through an unusable exit. A reviewed identical duplicate reports no second amounts.",
        "disproof": "A duplicate label on an open lot cannot close it. Zero net settlement is distinct from an unknown amount.",
        "next_test": "Check that downstream presentation keeps unknown amounts distinct from zero and never posts an exposure as another debit.",
        "limits": "Fictional single-lot evidence only. The independent review attests entry identity and any identical prior settlement. No earlier receipt is present to authenticate that claim.",
    }
