"""Retention of one independent fictional opening after a later withdrawal."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


def proof():
    reader = run_path(str(Path(__file__).resolve().parents[1] / "next" / "closed.py"))
    check = reader["check"]
    case, records = reader["example"]()
    original = deepcopy(records)
    debit = original["entry"]["debit"]
    miss = dict(case["paper"], entry_at=None, entry_confirmed=False, entry_units=None,
                debit=None, exit_at=None, exit_confirmed=False, exit_units=None, credit=None)
    cases = {
        "practice lost": {k: v for k, v in case.items() if k != "receipt"},
        "approval withdrawn": dict(case, market_review=False),
        "conflicting miss": dict(case, paper=miss),
        "malformed packet": {"paper": {}},
    }
    outcomes = {}
    for name, packet in cases.items():
        for claimed in (False, True):
            changed = dict(packet, paper=dict(packet["paper"], already_counted=claimed))
            report = check(changed, records)
            if (report["protected_debit"] != debit or report["net"] is not None
                    or report["closing_cash"] is not None or report["state"] == "duplicate"
                    or (name == "conflicting miss" and report["state"] != "conflicting_miss")
                    or records != original):
                raise AssertionError((name, claimed, report))
            outcomes[name + (" with duplicate claim" if claimed else "")] = report["state"]
    return dict(checks=len(outcomes), protected_debit=debit, outcomes=outcomes,
                decision="The known opening remains protected. No withdrawal or duplicate claim settled cash.",
                scope="The independently retained entry is intact in every fictional case.")
