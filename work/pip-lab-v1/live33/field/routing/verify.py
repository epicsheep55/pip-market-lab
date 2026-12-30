"""Read-only Python 3.12 recheck of the operator-supplied public receipts."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import json

HERE = Path(__file__).resolve().parent
lead = run_path(str(HERE / "reconcile.py"))
need, read = lead["need"], lead["read"]
reconcile, aggregate = lead["reconcile"], lead["aggregate"]
OP, WINDOW = lead["OP"], lead["WINDOW"]
DATASET_PIN = "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"


def match_dataset(pins, screens, totals):
    dataset = read(HERE.parent / "dataset" / "Receipt.json", DATASET_PIN)
    seq = dataset["sequence"]
    need(dataset["scope"] == "final" and dataset["aggregate_complete"] is True
         and dataset["discrepancies"] == [] and seq["complete_sequence"] is True
         and dataset["cycles"] == list(WINDOW) and seq["first_count"] == 1
         and seq["observed"] == len(screens) and not seq["missing"], "dataset coverage")
    need(dataset["source_schema"]["classifier"] == lead["PIN"]
         and dataset["files"]["First.json"] == lead["FIRST"], "receipt or vocabulary mismatch")
    need(all(dataset["files"][f"screens/{i}.json"] == digest for i, digest in pins.items()),
         "different cycle inputs")
    actual = {key:totals[key] for key in ("candidates", "skipped", "requested", "failed",
                                          "complete", "reports", "unmatched")}
    actual["omissions"] = sum(s["counts"]["omissions"] for s in screens)
    for field in ("approved", "ballots", "entered", "matched", "reference"):
        actual[field] = sum(s["row_counts"].get(field, 0) for s in screens)
    need(actual == dataset["totals"], "cross-team counts disagree")


def exercise(first, first_screen):
    """Change exactly one piece of public evidence at a time."""
    anchor = deepcopy(first_screen)
    row = deepcopy(anchor)
    row["cycle"] += 1
    row["at"] += 10
    row["counts"]["now_ms"] += 10_000
    controls = 0

    def refuse(batch):
        nonlocal controls
        try:
            aggregate(first, batch)
        except ValueError:
            controls += 1
            return
        raise AssertionError("bad publication counted")

    refuse([anchor, anchor])
    refuse([anchor, row | {"cycle": WINDOW[-1] + 1}])
    refuse([anchor, row | {"at": anchor["at"]}])
    refuse([anchor | {"at": anchor["at"] - 1}])
    for labels in ({"safety": True}, {"safety": 3, "unknown": 0}, {"safety": 2},
                   {"wrong": 3}, {"safety": 2, "complete": 1}, {"entry_http": 3}):
        refuse([anchor, row | {"label_totals": labels}])
    for fields in ({"requested": 1}, {"complete": 1}, {"fresh_until_ms": 1},
                   {"candidates": 4}, {"reports": 2}, {"now_ms": 1}):
        refuse([anchor, row | {"counts": row["counts"] | fields}])
    refuse([anchor, row | {"row_counts": row["row_counts"] | {"fresh_rows": 1}}])
    gap = aggregate(first, [anchor, row | {"cycle": WINDOW[2]}])
    need(gap["slot_count"] == 2 and gap["missing"][0] == WINDOW[1], "gap overwritten")

    # The 12-cycle report has no HTTP call count. Only a literal response label
    # is direct evidence of that status. Neither a skip nor a timeout implies it.
    classify = run_path(str(lead["CLASS"]))["classify"]
    literals = run_path(str(lead["CLASS"]))["_EXACT"]
    for code, description in {
        "safety": "Quote skipped after a failed safety check",
        "recency": "Quote skipped · no verified recent independent sale",
        "entry_split_refused": "entry unsupported route split",
    }.items():
        need([label for label in literals if classify(label) == code] == [description],
             "non-unique exact reason")
    examples = {}
    for raw, direct in (("entry unsupported route split", 0), ("entry quote timed out", 0),
                        ("entry HTTP 503", 1), ("entry on cooldown", 0),
                        ("entry no public Jupiter quote (HTTP 400)", 1), ("entry rate limited", 1)):
        code = classify(raw)
        scenario = row | {"counts": row["counts"] | {"requested": 1}, "skipped": 2, "failed": 1,
                          "label_totals": {"safety": 2, code: 1}}
        result = reconcile(scenario)
        need(result["known_http"] == direct and result["failed"] == result["requested"] == 1
             and result["complete"] == result["fresh_matched"] == 0, "false attribution")
        examples[code] = direct

    # Unknown labels can be allocated by conservation only. They cannot acquire a cause.
    mixed = scenario | {"label_totals": {"safety": 1, "unknown": 2}}
    result = reconcile(mixed)
    need(result["unresolved_skips"] == result["unresolved_failures"] == 1
         and not result["known_http"], "unknown leak")
    empty = row | {"label_totals": {}, "row_counts": {}, "skipped": 0,
                   "counts": row["counts"] | {"candidates": 0, "reports": 0}}
    need(aggregate(first, [anchor, empty])["slot_count"] == 2, "dropped empty cycle")
    # A pre-request refusal does not become provider evidence when marks are available.
    safety = classify("Quote skipped after a failed safety check")
    guarded = reconcile(anchor | {"label_totals": {safety: 3}, "price_marks": True})
    need(guarded["requested"] == guarded["known_http"] == 0, "price mark counted")
    # Reconcile all permitted labels independently of the observed label mix.
    for code in lead["CODES"]:
        seed = deepcopy(row)
        seed["label_totals"] = {code: 3}
        if code == "complete":
            seed["skipped"] = 0
            seed["counts"].update(requested=3, complete=3, fresh_until_ms=seed["counts"]["now_ms"])
            seed["row_counts"]["fresh_rows"] = 1
        elif code not in lead["SKIP"]:
            seed.update(skipped=0, failed=3)
            seed["counts"]["requested"] = 3
        computed = reconcile(seed)
        need(computed["known_http"] == (3 if code in lead["HTTP"] else 0), "HTTP label changed")
        need(computed["fresh_matched"] == int(code == "complete"), "false fresh pair")
    return dict(refusals=controls, example_http_status_labels=examples,
                ambiguous_rows=2, blank_maintained=True, empty_slot_included=True,
                reason_codes=len(lead["CODES"]))


def dependencies():
    return {name: run_path(str(HERE / (name + ".py"))) for name in
            ("barriers/first", "barriers/overlap", "critic/check")}


def check(pins=None):
    if pins is None:
        pins = json.loads((HERE / "Result.json").read_bytes(), object_pairs_hook=lead["unique"])["pins"]
    first, screen = lead["initial"]()
    need(aggregate(first, [screen]) == json.loads((HERE / "FirstEvidence.json").read_bytes()),
         "first-pass evidence drift")
    need(list(pins) == [str(i) for i in WINDOW], "slot numbering")
    screens = []
    for cycle in WINDOW:
        pin = pins[str(cycle)]
        if pin is not None:
            supplied = read(OP / "screens" / f"{cycle}.json", pin)
            need(supplied["cycle"] == cycle, "misnamed cycle")
            screens.append(supplied)
    summary = aggregate(first, screens)
    controls = exercise(first, screen)
    independent = {}
    for name, module in dependencies().items():
        module["check"]()
        independent[name] = module["check_packet"](screens)
        if name == "barriers/overlap":
            controls["empty_regression"] = module["boundaries"]()
    totals = summary["totals"]
    match_dataset(pins, screens, totals)
    for field in ("candidates", "skipped", "requested", "failed", "complete"):
        need(totals[field] == independent["barriers/first"][field] == independent["critic/check"][field],
             "independent total mismatch")
    critic = independent["critic/check"]
    need(critic["reasons"] == summary["labels"], "independent label mismatch")
    need(critic["fresh_lower"] <= totals["fresh_matched"] <= critic["fresh_upper"],
         "inconsistent matched-pair freshness")
    need(independent["barriers/first"]["reasons"] ==
         {key:value for key, value in summary["labels"].items() if key in lead["SKIP"]},
         "independent skip reason mismatch")
    overlap = independent["barriers/overlap"]
    need(overlap["safety"] == totals["safety"] and overlap["migration_yes"] == totals["migration_yes"],
         "independent overlap mismatch")
    need(totals["reports_safety_migration_no_rug_lower"] <=
         totals["reports_safety_migration_no_rug_upper"] <= overlap["bounds"]["all_three"][1],
         "group intersection bounds")
    return dict(summary=summary, independent=independent, controls=controls)


if __name__ == "__main__":
    expected = json.loads((HERE / "Result.json").read_bytes(), object_pairs_hook=lead["unique"])
    actual = check(expected["pins"])
    need(actual == expected["evidence"], "changed evidence")
    checks = {name:run_path(str(HERE / (name+".py")))["check"]()
              for name in ("split_check", "barriers/split", "critic/precedence")}
    need(checks == json.loads((HERE / "SplitEvidence.json").read_bytes()), "split test changed")
    print("PIP-332 field routing verified", actual["summary"]["slot_count"], actual["summary"]["labels"])
    print("Unchanged route results", checks["split_check"]["preserved"])
