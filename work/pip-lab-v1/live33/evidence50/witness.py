"""PIP-460 single fictional opening with separately pinned profile and closing records.

A closed illustrative case, not a general position manager or evidence intake.
The illustrative profile decision and rule due time are inputs from another
review, never conclusions drawn from a watch quote, vote count or cash cap.
"""
from copy import deepcopy
from hashlib import sha256
from json import dumps
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
watch = run_path(str(HERE / "acceptance.py"))["assess"]
inputs = run_path(str(HERE / "fiction.py"))["inputs"]


def digest(value):
    raw = dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(raw).hexdigest()


def example():
    """One invented $8 trial after a different 50 cent exercise, in micro-USDC."""
    case = inputs()
    paper = case["paper"]
    paper.update(entry_units=701, exit_units=701, debit=401600, credit=385774)
    entry = dict(id="buy-B", signal="example-A", rule="fixed-A", frozen=1100, signal_at=1200,
                 profile="paper8", balance=8000000, equity=8000000, available=8000000,
                 open_commitments=0, tier="fictional-tier", exact_input=400000, at=1201,
                 asset=3, pool=4, pair_at_profile=True, size_checked=True, costs_checked=True,
                 debit=401600, lot=701, tolerance_and_source_checked=True, stop_checked=True,
                 fresh_review=True, votes=12, yes=10, rug=True, macro=True, no_veto=True,
                 required_roles_and_full_checks=True, unseen_reserved=True,
                 qualified_rule=True, source="fictional-paper", due=98401)
    exit_ = dict(id="sale-B", entry="buy-B", signal="example-A", rule="fixed-A",
                 asset=3, pool=4, source="fictional-paper", lot=701, at=98401,
                 scheduled_or_first_stop=True, costs_checked=True, net_credit=385774)
    review = dict(observer="fictional-source", reviewer="fictional-reviewer", at=98402,
                  entry=digest(entry), sale=digest(exit_), opening_cash=8000000,
                  after_entry=7598400, after_sale=7984174)
    return case, dict(entry=entry, sale=exit_, review=review)


def check(case, records=None):
    """Compare to a fixed independent example. Changing the fixture never grants real credit."""
    base = watch(case)
    result = dict(fictional=True, official=1, verified_trades=0, live_authority=False,
                  credit_added=0, authenticated=False, practice_stage=base["stage"],
                  state="withheld", protected_debit=None, net=None, closing_cash=None)
    if base["stage"] != 4:
        return dict(result, state="practice_incomplete")
    preliminary = base["close_state"]
    if preliminary in ("duplicate", "missed"):
        return dict(result, state=preliminary)
    if base["terms"]["state"] == "outstanding":
        result.update(protected_debit=base["terms"]["protected_debit"])
    expected, archive = example()
    try:
        paper = case["paper"]
        # Never accept a fabricated alternative by comparing only to its own review.
        if type(records) is not dict or set(records) != {"entry","sale","review"}:
            return dict(result, state="entry_or_review_absent")
        if digest(records["entry"]) != digest(archive["entry"]):
            return dict(result, state="entry_unmatched")
        e = records["entry"]
        for name in ("mode","case_id","profile","source_unseen","independent","rule","frozen_at",
                     "signal_at","entry_at","entry_confirmed","eligible_rule","entry_units","debit"):
            if digest(paper[name]) != digest(expected["paper"][name]):
                return dict(result, state="entry_unmatched")
        # The entry is known independently of the later sale. Loss of an exit or
        # final review must not zero this exposure, release cash or create a net.
        result.update(protected_debit=e["debit"])
        if preliminary != "complete":
            return dict(result, state="exit_pending" if preliminary == "open" else "withheld")
        if digest(records["sale"]) != digest(archive["sale"]):
            return dict(result, state="sale_unmatched")
        if digest(records["review"]) != digest(archive["review"]):
            return dict(result, state="review_unmatched")
        if digest(paper) != digest(expected["paper"]):
            return dict(result, state="claim_unmatched")
        r, x = records["review"], records["sale"]
        if (r["entry"] != digest(e) or r["sale"] != digest(x) or r["observer"] == r["reviewer"]
                or e["lot"] != x["lot"] or x["at"] != e["due"] or x["entry"] != e["id"]
                or x["signal"] != e["signal"] or x["rule"] != e["rule"]
                or x["asset"] != e["asset"] or x["pool"] != e["pool"] or x["id"] == e["id"]
                or e["at"] >= x["at"] or r["at"] < x["at"]
                or r["after_entry"] != r["opening_cash"] - e["debit"]
                or r["after_sale"] != r["after_entry"] + x["net_credit"]
                or base["terms"]["settled_net"] != r["after_sale"] - r["opening_cash"]):
            raise ValueError("fixture disagreement")
        return dict(result, state="matched_example", protected_debit=0,
                    net=base["terms"]["settled_net"], closing_cash=r["after_sale"])
    except (KeyError, TypeError, ValueError, RecursionError, OverflowError):
        return result


def proof():
    case, archive = example()
    positive = check(case, archive)
    assert positive["state"] == "matched_example" and positive["net"] == -15826
    assert positive["closing_cash"] == 7984174 and not positive["verified_trades"]
    assert check(case)["state"] == "entry_or_review_absent"
    assert check(inputs(), archive)["state"] == "entry_unmatched"
    tests = 3
    for namespace, original in archive.items():
        for field in original:
            changed = deepcopy(archive)
            del changed[namespace][field]
            value = check(case, changed)
            assert value["net"] is None and value["verified_trades"] == 0
            if namespace != "entry":
                assert value["protected_debit"] == 401600
            tests += 1
    changed = deepcopy(archive)
    changed["entry"]["exact_input"] = 500000
    changed["review"]["entry"] = digest(changed["entry"])
    assert check(case, changed)["state"] == "entry_unmatched"
    duplicate = deepcopy(case)
    duplicate["paper"]["already_counted"] = True
    assert check(duplicate, archive)["state"] == "duplicate"
    missing = deepcopy(case)
    missing["paper"].update(exit_confirmed=False, exit_at=None, exit_units=None, credit=None)
    held = check(missing, archive)
    assert held["state"] == "exit_pending" and held["protected_debit"] == 401600
    return dict(checks=tests+3, fictional_close=positive, fictional_missing=held,
                scope="One fixed pair of separate fictional records. No certification of actual size, rule, ballots, reviewer, custody or source.")
