"""Retain the first overdraw counterexample separately from the 78 original checks."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[1]
# Only paper.debit was changed. This was observed on the first public matrix.
FIRST_FAILURE = dict(profile="paper8", changed_debit=99999999999, stage=4,
                     quote_state="paired", close_state="complete", official=1,
                     verified_trades=0, ready=False, live_authority=False)


def proof(assess=None):
    """Pass the integrated wrapper to retest without changing the original evidence."""
    if assess is None:
        assess = run_path(str(ROOT / "matrix.py"))["assess"]
    base = run_path(str(ROOT / "fiction.py"))["inputs"]()
    if base["paper"]["profile"] != FIRST_FAILURE["profile"]:
        raise ValueError("The single opening balance fixture changed")
    cases = (("control", {}, "complete"),
             ("first overdraw", {"debit": FIRST_FAILURE["changed_debit"]}, "withheld"),
             ("one unit above opening cash", {"debit": 8000001}, "withheld"),
             ("missing exit proceeds", {"credit": None}, "withheld"),
             ("independently confirmed zero proceeds", {"credit": 0}, "complete"))
    failed = []
    for name, changes, expected in cases:
        case = deepcopy(base)
        case["paper"].update(changes)
        result = assess(case)
        wanted = dict(stage=4, quote_state="paired", close_state=expected, official=1,
                      verified_trades=0, ready=False, live_authority=False)
        if any(type(result.get(k)) is not type(v) or result[k] != v for k,v in wanted.items()):
            failed.append(dict(case=name, expected=expected,
                               actual={k: result.get(k) for k in wanted}))
    return dict(checks=len(cases), failures=len(failed), affected=failed,
                preserved_initial_failure=FIRST_FAILURE.copy(), passed=not failed)
