"""Reconcile PIP-60 publication dictionaries with previously authenticated (visits, causes) tuples."""
from collections import Counter
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

A = SimpleNamespace(**run_path(str(Path(__file__).resolve().parent / "arithmetic.py")))
RENAMED = {
    "rows": "rows", "histories": "histories", "gate_yes": "gate_pass", "gate_no": "gate_no",
    "both": "both_veto", "ten": "ten", "required": "actual", "approved": "approved",
    "repeats": "repeat_reviews", "first_pool": "first_pool", "first_20m": "first_20m",
    "verified": "full_quote", "route_three_no": "three_route_no", "gate_same_three": "shared_gate_and_three",
    "other_ten": "gate_only_ten", "other_required": "gate_only",
}


def same(actual, expected, key):
    if type(actual) is not type(expected):
        raise ValueError("wrong type at " + key)
    if type(actual) is dict:
        A.need(set(actual) == set(expected), "fields at " + key)
        for k in actual:
            same(actual[k], expected[k], key + "." + k)
    elif type(actual) is list:
        A.need(len(actual) == len(expected), "length at " + key)
        for i, (x, y) in enumerate(zip(actual, expected)):
            same(x, y, key + "." + str(i))
    else:
        A.need(actual == expected, "incorrect " + key)


def window(i, pair):
    v, f = pair
    result = A.verify(i, v, f)
    counts = {k: result[name] for k, name in RENAMED.items()}
    pos = f["all"]["by_cause"].get("positive", {})
    counts["gate_three_no"] = result["three_route_no"] - pos.get("route_no_3", 0)
    A.need(counts["first_pool"] + counts["repeats"] == counts["rows"], "visit identity")
    return dict(index=i, seconds=result["seconds"], regular=result["regular"], gap=result["gap"],
                best=result["highest"], totals=counts, causes=result["causes"], histogram=v["all"]["histogram"],
                negative=v["all"]["negative"])


def combine(entries):
    kept = [x for _, x in entries if x is not None]
    totals = ({k: sum(v["totals"][k] for v in kept) for k in RENAMED.keys() | {"gate_three_no"}}
              if kept else None)
    def combine_columns(key):
        # Counter addition would silently drop roles with no NO votes.
        labels = set().union(*(v[key].keys() for v in kept))
        return {role: sum(v[key].get(role, 0) for v in kept) for role in labels}
    return dict(periods=len(entries), missing=[i for i, v in entries if v is None], recorded=len(kept),
                regular=sum(v["regular"] for v in kept), empty=sum(v["totals"]["rows"] == 0 for v in kept),
                observed_seconds=sum(A.WINDOWS[i][1] - A.WINDOWS[i][0] for i, v in entries if v is not None),
                longest_bound=max((v["gap"] for v in kept), default=None),
                best=max((v["best"] for v in kept if v["best"] is not None), default=None),
                totals=totals, causes=combine_columns("causes"), negative=combine_columns("negative"), windows=kept)


def verify(body, items):
    A.need(len(items) in (5, 14), "window count")
    entries = [(i, window(i, pair) if pair is not None else None) for i, pair in enumerate(items)]
    A.need(set(body) == {"pin", "ids", "through", "initial", "underway", "prior_followup", "additional", "complete"},
           "publication shape")
    A.need(body["through"] == A.EDGES[len(entries)] and len(body["ids"]) == len(entries), "report horizon")
    A.need(all((receipt == "missing") == (source is None) for receipt, source in zip(body["ids"], items)),
           "missing receipts")
    groups = dict(initial=entries[:1], underway=entries[1:2], prior_followup=entries[2:5],
                  additional=entries[5:], complete=entries)
    for label, group in groups.items():
        same(body[label], combine(group), label)
    if len(items) == 14:
        fold = A.day(items)["available_only"]
        A.need((fold["available"], fold["regular"], fold["seconds_available"], fold["empty"]) ==
               tuple(body["complete"][k] for k in ("recorded", "regular", "observed_seconds", "empty")),
               "whole-day coverage")
    return True
