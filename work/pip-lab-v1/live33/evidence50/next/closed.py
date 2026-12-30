"""PIP-460 preserve a known fictional debit until a matching review exists."""
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
OLD = run_path(str(ROOT / "witness.py"))
example, digest = OLD["example"], OLD["digest"]


def check(case, records=None):
    # A self-declared duplicate cannot bypass the original proof of settlement.
    claimed = (type(case) is dict and type(case.get("paper")) is dict and
               case["paper"].get("already_counted") is True)
    normalized = dict(case, paper=dict(case["paper"], already_counted=False)) if claimed else case
    decision = OLD["check"](normalized, records)
    if decision["state"] == "matched_example":
        if claimed:
            return dict(decision, state="duplicate", protected_debit=None,
                        closing_cash=None, net=None)
        return decision
    # Inspect the retained opening on its own. A lost review, amended sale,
    # duplicate claim or withdrawal of practice evidence cannot release a lot.
    original = example()[1]["entry"]
    try:
        known = type(records) is dict and digest(records.get("entry")) == digest(original)
    except (TypeError, ValueError, OverflowError, RecursionError):
        known = False
    if known:
        if decision["state"] == "missed":
            decision.update(state="conflicting_miss")
        decision.update(protected_debit=original["debit"], closing_cash=None, net=None)
    return decision


def proof():
    case, book = example()
    original = OLD["check"]
    absent = {k: v for k, v in book.items() if k != "sale"}
    duplicate = dict(case, paper=dict(case["paper"], already_counted=True))
    bad = dict(book, review=None)
    for candidate, records in [(case, absent), (duplicate, bad)]:
        assert original(candidate, records)["protected_debit"] is None
        trial = check(candidate, records)
        assert trial["protected_debit"] == 401600 and trial["net"] is None
        assert trial["state"] != "duplicate"
    assert check(case, book)["net"] == -15826
    assert check(duplicate, book)["state"] == "duplicate"
    assert check(dict(case, providers="stale"), book)["protected_debit"] == 401600
    return dict(checks=7, initial_failure_preserved=True,
                decision="Verify a duplicate against the same close before suppressing its debit.",
                scope="One known fictional entry. Missing or changed records cannot prove a new sale.")
