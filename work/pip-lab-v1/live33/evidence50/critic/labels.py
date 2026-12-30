"""Check PIP-460 handoff claims by independently classifying each column."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


def column(*groups):
    return {event: label for label, events in groups for event in events.split()}


PRE = "complete_no_demand missing_risk_report documented_safety_refusal independent_reference"
PAIR = "safety_unavailable veto_with_pair pair_review_absent reviewed_pair costs_reviewed"
EXPECTED = {
    "requested": (True, column((None, "unknown_population"), (False, PRE))),
    "http_observed": (True, column((None, "unknown_population reader_reached covered_summary"),
                                   (False, PRE+" reader_local_refusal"))),
    "price": ("none", column(("unknown", "unknown_population"), ("reference", "independent_reference"),
                            ("summary", "covered_summary"), ("expired", "expired_at_review"),
                            ("other_amount", "other_amount"), ("pair", PAIR))),
    "safety": ("unconfirmed", column(("unknown", "unknown_population"),
                                   ("not_applicable", "complete_no_demand"),
                                   ("missing", "missing_risk_report safety_unavailable"),
                                   ("rejected", "documented_safety_refusal veto_with_pair"),
                                   ("accepted", "expired_at_review other_amount pair_review_absent reviewed_pair costs_reviewed"))),
    "exercise_step": (1, column((2, "expired_at_review other_amount pair_review_absent"),
                               (3, "reviewed_pair"), (4, "costs_reviewed"))),
    "diagnostic": (None, column(("demand_unknown", "unknown_population missing_risk_report"),
                               ("not_needed", "complete_no_demand documented_safety_refusal"),
                               ("unknown", "reader_reached"), ("required_but_skipped", "reader_local_refusal"),
                               ("rejected", "entry_refused"), ("timeout", "sale_timeout"), ("one_way", "one_leg"),
                               ("unconfirmed", "independent_reference covered_summary"), ("paired", PAIR),
                               ("time_invalid", "expired_at_review"), ("wrong_size", "other_amount"))),
}


def validate(report):
    for key, target in dict(fictional=True, official=1, verified_trades=0, credit_added=0,
                            live_authority=False, checks=18).items():
        if type(report.get(key)) is not type(target) or report[key] != target:
            raise ValueError(key)
    labels = EXPECTED["diagnostic"][1]
    rows = report["cases"]
    if len(rows) != len(labels) or {r["case"] for r in rows} != set(labels):
        raise ValueError("Unrecognized, missing or duplicated case")
    for row in rows:
        if row.keys() != set(EXPECTED) | {"case", "limit"} or not row["limit"].strip():
            raise ValueError("Missing caveat or extra claim")
        for field, (fallback, overrides) in EXPECTED.items():
            expected = overrides.get(row["case"], fallback)
            if type(row[field]) is not type(expected) or row[field] != expected:
                raise ValueError((row["case"], field))


def proof():
    result = run_path(str(Path(__file__).resolve().parents[1] / "next" / "market.py"))["proof"]()
    validate(result)
    edits = {
        "unknown_population": ("requested", False), "complete_no_demand": ("http_observed", True),
        "missing_risk_report": ("diagnostic", "time_invalid"),
        "documented_safety_refusal": ("requested", True), "reader_reached": ("http_observed", True),
        "reader_local_refusal": ("requested", False), "entry_refused": ("price", "pair"),
        "sale_timeout": ("diagnostic", "time_invalid"), "one_leg": ("price", "pair"),
        "independent_reference": ("http_observed", True), "covered_summary": ("http_observed", False),
        "safety_unavailable": ("exercise_step", 2), "veto_with_pair": ("safety", "accepted"),
        "expired_at_review": ("safety", "missing"), "other_amount": ("price", "pair"),
        "pair_review_absent": ("exercise_step", 3), "reviewed_pair": ("exercise_step", 4),
        "costs_reviewed": ("verified_trades", 1),
    }
    bad = []
    for i, row in enumerate(result["cases"]):
        field, change = edits[row["case"]]
        sample = deepcopy(result)
        sample["cases"][i][field] = change
        bad.append(sample)
    bad.extend(dict(result, **{k: v}) for k, v in
               (("official", 2), ("credit_added", 1), ("verified_trades", 1), ("live_authority", True)))
    for trial in bad:
        try:
            validate(trial)
        except ValueError:
            continue
        raise AssertionError("An unsupported label or credit survived")
    return dict(cases=len(edits), rejected=len(bad), checks=len(edits)+len(bad),
                verified_trades=0, official=1, live_authority=False,
                decision="A reader handoff can leave dispatch unknown. A local refusal was requested but unsent. A pre-reader refusal was neither.",
                disproof="A reference cannot establish target dispatch. Expiry can follow market approval, while a missing risk report cannot establish approval.")
