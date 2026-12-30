"""Necessary arithmetic bound for one fictional opening. This cannot approve sizing."""
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
_close = run_path(str(HERE / "close.py"))["assess"]
_terms = run_path(str(HERE / "retention.py"))["terms"]
START_MICRO_USDC = 8_000_000


def assess(paper):
    """Report only. No posting, funding decision or authorization."""
    state = _close(paper)
    # A coherent miss has no purchase, so there is no debit to bound.
    if state != "missed":
        debit = paper.get("debit") if type(paper) is dict else None
        if type(debit) is not int or not 1 <= debit <= START_MICRO_USDC:
            return {"close_state": "withheld",
                    "terms": {"state": "unknown", "protected_debit": None, "settled_net": None}}
    return {"close_state": state, "terms": _terms(paper, state)}


def proof():
    case = run_path(str(HERE.parent / "fiction.py"))["close_case"]()
    checks = 0

    def test(paper, expected, status, protected=None, net=None):
        nonlocal checks
        result = assess(paper)
        if result != {"close_state": expected, "terms": dict(
                state=status, protected_debit=protected, settled_net=net)}:
            raise ValueError(f"opening bound check {checks + 1}")
        checks += 1

    huge = 99_999_999_999
    if _close(dict(case, debit=huge)) != "complete":
        raise ValueError("first-pass counterexample changed")
    checks += 1
    opened = dict(case, exit_confirmed=False, exit_at=None, exit_units=None, credit=None)
    missed = dict(opened, entry_confirmed=False, entry_at=None, entry_units=None,
                  debit=None, expected_exit_at=None, exit_case=None, rule_at_exit=None)
    test(case, "complete", "settled", 0, -15826)
    test(dict(case, already_counted=True), "duplicate", "already_recorded")
    test(missed, "missed", "never_purchased", 0)
    for debit in (1, 620001, 7_999_999, 8_000_000):
        # Hold the rest fixed. The endpoints are arithmetic fixtures only.
        test(dict(case, debit=debit, credit=0), "complete", "settled", 0, -debit)
        test(dict(case, debit=debit, credit=None), "withheld", "outstanding", debit)
        test(dict(opened, debit=debit), "open", "outstanding", debit)
        test(dict(missed, debit=debit), "withheld", "unknown")
    for bad in (8_000_001, huge, -1, 0, True, False, 1.0, 8_000_000.0, "1", None):
        for variant in (case, opened, dict(case, already_counted=True),
                        dict(case, exit_units=992), dict(opened, already_counted=True)):
            test(dict(variant, debit=bad), "withheld", "unknown")
    test({k: v for k, v in case.items() if k != "debit"}, "withheld", "unknown")
    test(dict(missed, entry_at=1201), "withheld", "unknown")
    test(dict(missed, entry_confirmed=True), "withheld", "unknown")
    test(None, "withheld", "unknown")
    return {
        "checks": checks,
        "decision": "Withhold any claimed first debit outside 1 through 8,000,000 integer micro-USDC. Keep both amounts unknown.",
        "disproof": "The earlier mapper accepted a debit of 99,999,999,999. The bound rejects it even with a duplicate or missing exit. Zero recovery is a known amount.",
        "next_test": "Check the shared mapper cannot bypass the bound when a claimed prior settlement is supplied.",
        "limits": "Only one fictional opening balance. Passing this arithmetic bound cannot establish an approved funded size or permit a whole-balance purchase.",
    }
