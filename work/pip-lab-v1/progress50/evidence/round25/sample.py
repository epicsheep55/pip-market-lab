"""Bind the anonymous public sample to the two reviewers, without reading any live source."""
import hashlib
import json


PLAN = "6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135"
CONFIRMATION = "3f26960b16f05b206706efa8187b31f6302e431ec78170aadc154b261c05ab08"
INDEPENDENT = "Result.json"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    result = dict(items)
    require(len(items) == len(result), "Duplicate JSON keys")
    return result


def read(raw):
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "Non-finite value"))


def check(raw, pinned):
    """Check matching reports, never independently choose or price a candidate."""
    require(sha(raw["confirmation"]) == pinned and sha(raw["plan"]) == PLAN,
            "Unreviewed confirmation or changed protocol")
    confirm = read(raw["confirmation"])
    require(type(confirm) is dict and set(confirm) == {
        "confirmed", "selected", "rows", "findings", "independent", "proof",
        "live_authority", "trades"}, "Bad operator confirmation")
    for name in ("rows", "findings", "independent", "proof"):
        require(sha(raw[name]) == confirm[name], "Changed " + name)
    require(raw["proof"].strip(), "Empty independent review")
    found, second, rows = (read(raw[k]) for k in ("findings", "independent", "rows"))
    require(type(rows) is list and len(rows) > 0 and type(found) is dict and type(second) is dict,
            "Missing projection or review")
    require(found["rows"] == second["rows_sha256"] == confirm["rows"], "Wrong evidence")
    require(all(found[k] is True for k in ("reference_only", "disarmed_before",
                "disarmed_after", "no_rotation_during_read")) and second["coverage"]["ok"] is True,
            "Missing review safeguards")
    for value in (found["observations"], found["raw_validated"], second["count"]):
        require(type(value) is int and value == len(rows), "Row count mismatch")
    for value in (found["unreadable"], found["fresh_trades"], second["forward_trades"], confirm["trades"]):
        require(type(value) is int and value == 0, "Sample cannot provide trades")
    require(all(v is False for v in (found["route_verified"], found["costs_verified"],
                                     second["approval_granted"], confirm["live_authority"])),
            "Unsupported progression")
    for key in ("qualifying", "exact50"):
        for listing in (second[key], found[key]):
            require(type(listing) is list and all(type(i) is int and 0 <= i < len(rows) for i in listing)
                    and listing == sorted(set(listing)), "Malformed row list")
        require(second[key] == found[key], "Reviewer disagreement on " + key)
    indexes = found["qualifying"]
    require(set(found["exact50"]) <= set(indexes)
            and found["rejected"] == second["rejected"] == len(rows)-len(indexes),
            "Inconsistent qualification counts")
    selected = indexes[0] if indexes else None
    for value in (found["selected"], second["first"], confirm["selected"]):
        require(type(value) is type(selected) and value == selected, "Wrong first example")
    match = selected is not None
    exact = selected in found["exact50"]
    require(confirm["confirmed"] is match and second["outcome"] == ("market example" if match else "no match")
            and found["selected_exact50"] is exact
            and second["chosen_exact50"] is (exact if match else None), "Inconsistent confirmation")
    if match:
        require(type(rows[selected]["i"]) is int and rows[selected]["i"] == selected, "Missing example")
    return dict(confirmed=match, selected=selected, observations=len(rows),
                qualifying=len(indexes), selected_exact50=exact if match else None,
                route_verified=False, costs_verified=False, trades=0)


def inspect(root):
    """A missing, edited or unsigned sample cannot affect eligibility."""
    if CONFIRMATION is None:
        return {"confirmed": False, "state": "No reviewed sample attached"}, {}
    try:
        names = {"plan": "steps/sample/Plan.md", "confirmation": "steps/sample/Confirmation.json",
                 "rows": "steps/sample/Rows.json", "findings": "steps/sample/Findings.json",
                 "independent": "execution/round24/" + INDEPENDENT, "proof": "execution/round24/Review.md"}
        raw = {k: (root / name).read_bytes() for k, name in names.items()}
        outcome = check(raw, CONFIRMATION)
        outcome["state"] = "Dated market example" if outcome["confirmed"] else "No qualifying example"
        return outcome, {name: sha(raw[k]) for k, name in names.items()}
    except (KeyError, IndexError, ValueError, TypeError, OSError):
        return {"confirmed": False, "state": "Missing evidence or disagreement. Withhold market credit."}, {}
