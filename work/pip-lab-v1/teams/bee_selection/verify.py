"""Reconcile the three PIP-166 calculations with exact fractions."""
from datetime import datetime
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE = Path(__file__).resolve().parent
lead = run_path(str(HERE/"weekly.py"))
require = lead["require"]


def digest(path):
    return sha256((HERE/path).read_bytes()).hexdigest()


def ratio(x):
    return F(x["factor"]) if x is not None else None


def independent(x):
    return F(x["numerator"], x["denominator"]) if x is not None else None


def key(name):
    return "equal" if name == "thirds" else name.lower()


def usd(x):
    return f"{float(8*x):.9f}"


def validate():
    files = ("Results.json", "review/Independent.json", "bounds/Bounds.json")
    a, b, c = [json.loads((HERE/f).read_bytes()) for f in files]
    require(lead["run"]() == a, "primary replay")
    require(a["sha256"]["hourly_csv"] == b["inputs"]["beebots-30-days-hourly.csv"] ==
            c["sha256"]["csv"], "source mismatch")
    require(a["sha256"]["Plan.md"] == b["inputs"]["Plan.md"] == c["sha256"]["protocol"],
            "plan mismatch")
    require(digest("review/check.py") == b["implementation_sha256"] and
            digest("bounds/bounds.py") == c["sha256"]["script"], "checker mismatch")
    require(a["source"]["missing"] == len(b["missing_utc"]) and
            a["source"]["observed"] == b["observed"] == c["observed"]["hours"], "coverage")
    require(a["continuous_decisions_utc"] == b["continuous_both"] and
            a["final_incomplete_hours"] == b["tail_hours"], "continuity")
    require(b["later_marks_replaced_for_all_three_decisions"] is True, "future leakage")
    raw = lead["parse"](lead["CSV"].read_bytes())
    future_tests = 0
    for x, y, z in zip(a["weeks"], b["weeks"], c["observed"]["weekly_factors"], strict=True):
        require(x["leader"].lower() == y["leader"] and x["leader"] == z["leader"] and
                x["primary_choice"].lower() == y["choice"] and x["primary_choice"] == z["chosen"],
                "choice")
        require(x["decision_utc"] == y["decision_utc"] == z["decision"] and
                x["delayed_start_utc"] == y["observation"]["start_utc"] and
                x["finish_utc"] == y["observation"]["end_utc"], "clock")
        require(x["lookback_missing"] == y["ranking"]["missing_count"] == z["ranking_gaps"] and
                x["measurement_missing"] == y["observation"]["missing_count"] == z["measurement_gaps"],
                "gaps")
        require(x["retained_first"] == y["retained"] and
                (x["next_leader"] or "").lower() == (y["after"] or ""), "retention")
        for series, value in x["prior"].items():
            require(ratio(value)-1 == independent(y["prior"][key(series)]), "input change")
        for series, value in x["outcome"].items():
            factor = ratio(value)
            require((factor-1 if value else None) == independent(y["returns"][key(series)]), "result")
            if key(series) in ("primary", "forced", "equal"):
                require((str(factor) if value else None) == z[key(series)], "bounds treatment")
        # Independently change each later recorded row on its own, preserving the chosen inputs.
        t = datetime.fromisoformat(x["decision_utc"])
        before = lead["choose"](raw, t)
        for h in raw:
            if h > t:
                require(lead["choose"](raw | {h:(1,2,3)}, t) == before, "post-decision change")
                future_tests += 1
    for ours, theirs in (("matched_prefix", "common_prefix"), ("full_schedule", "whole_schedule")):
        require(a[ours]["weeks"] == b[theirs]["weeks"], "duration")
        for series, value in a[ours]["compound"].items():
            require((8*ratio(value) if value else None) == independent(b[theirs]["end_usd"][key(series)]),
                    "chained value")
    prefix = {s:ratio(v) for s,v in a["matched_prefix"]["compound"].items()}
    whole = {s:ratio(v) for s,v in a["full_schedule"]["compound"].items()}
    require(whole["primary"] == prefix["primary"] < whole["cash"] and
            whole["thirds"] is None and whole["forced"] is None, "known cash comparison")
    algebra = c["algebra_for_unknown_endpoint"]
    threshold = whole["primary"]/prefix["thirds"]
    require(threshold == F(algebra["primary_beats_equal_iff_mean_of_three_endpoint_to_open_ratios_below"]),
            "thirds threshold")
    last = raw[datetime.fromisoformat(a["weeks"][-1]["delayed_start_utc"])]
    max_cents = algebra["largest_integer_cents_beating_forced"]
    forced_cut = whole["primary"]/prefix["forced"]*last[-1]
    require(max_cents < forced_cut <= max_cents+1, "integer boundary")
    reversals = []
    for trial in c["synthetic_only"]:
        fake = tuple(trial["endpoint_cents"][name] for name in lead["NAMES"])
        end_thirds = prefix["thirds"] * sum(F(y,x) for x,y in zip(last,fake,strict=True))/3
        require(end_thirds == ratio(trial["equal_thirds"]), "synthetic ratio")
        reversals.append(whole["primary"] > end_thirds)
    require(reversals == [True, False], "missing mark ambiguity")
    return dict(scope="Retrospective exact reconciliation of hypothetical equity exposure only.",
                files={file:digest(file) for file in files+("verify.py",)},
                weekly_choices_and_outcomes_matched=3, exact_weekly_prior_fractions=9,
                weekly_return_or_missing_checks=21, compound_or_missing_checks=14,
                altered_future_row_checks=future_tests, primary_synthetic_tests=len(a["synthetic"]),
                two_priced_weeks=dict(primary_minus_cash_usd=usd(prefix["primary"]-prefix["cash"]),
                    primary_minus_thirds_usd=usd(prefix["primary"]-prefix["thirds"]),
                    forced_minus_thirds_usd=usd(prefix["forced"]-prefix["thirds"])),
                all_three=dict(above_cash=False, above_equal_thirds=None, above_forced_leader=None,
                    strictly_beats_both=False, reason="Known cash deficit. Final peer prices unavailable."),
                missing_data_test=dict(synthetic_only=True,
                    final_week_equal_return_threshold_percent=f"{float((threshold-1)*100):.10f}",
                    greatest_boozy_cents_for_primary_to_beat_forced=max_cents,
                    primary_ahead_of_thirds_in_synthetic_examples=reversals))


if __name__ == "__main__":
    lead["save"]("Checks.json", validate())
