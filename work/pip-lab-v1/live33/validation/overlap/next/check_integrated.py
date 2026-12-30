"""Keep the original missing-clock negatives and add complete companion rows."""
from copy import deepcopy
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
S = runpy.run_path(str(HERE / "check_staged_producer.py"))
O = S["O"]
NOW = O["NOW"]


def verify(source=S["SOURCE"], *, expected_sha256=S["DIGEST"]):
    producer, fingerprint = S["load_functions"](source, expected_sha256=expected_sha256)
    reader = S["LEGACY"]["staged"](producer["validated_monitor"])
    summary = producer["summarize_quotes"]
    validate = producer["validated_monitor"]
    report = O["FIXTURE"]["report"]
    baseline = O["evaluate"](reader)
    differences = [n for n, expect, observed in baseline if expect != observed]
    if differences != [f"verified_{n}" for n in range(4)]:
        raise AssertionError(("Unexpected legacy differences", differences))
    for name, sample, expected in O["cases"]():
        if name not in differences:
            continue
        if validate(sample) != {} or report(reader, sample)["jupiter_quote_state"] != "invalid":
            raise AssertionError((name, "Missing clocks cannot substantiate a monitor"))
        companion = deepcopy(sample)
        companion["scans"][0].update(quote_at=NOW-20, exit_quote_at=NOW-14)
        actual = report(reader, companion)
        if (validate(companion) != companion["quote_monitor"]
                or (actual["jupiter_recent_prices"], actual["jupiter_recent_quotes"]) != expected):
            raise AssertionError((name, "Valid leg clocks should support the same summary"))

    bad_pairs = 0
    for case in S["CASES"]["cases"]():
        for i, original in enumerate(case["rows"]):
            if original["quote_coverage"] or original["quote_at"] is None:
                continue
            # Challenge the producer with an incorrect coverage assertion and original bad times.
            sample = S["status"](case)
            sample["scans"][i].update(quote_coverage=True, quote_status="Two-way quote checked",
                                      quote_at=original["quote_at"], exit_quote_at=original["exit_quote_at"])
            if summary(sample) != {}:
                raise AssertionError((case["id"], "Malformed pair claimed complete"))
            bad_pairs += 1
    if bad_pairs != 6:
        raise AssertionError(("Unexpected malformed pair count", bad_pairs))

    classification = runpy.run_path(str(HERE.parent / "check_classification.py"))["CASES"]
    known, unresolved = 0, []
    for name, label, requested, complete in classification:
        row = dict(quote_coverage=complete, quote_status=label)
        if complete:
            row.update(quote_at=NOW-20, exit_quote_at=NOW-14)
        result = summary(O["sample"](row=row))
        if requested is None:
            unresolved.append((name, result["requested"]))
        else:
            if (result["requested"], result["skipped"], result["complete"], result["failed"]) != (
                    int(requested), int(not requested), int(complete), int(requested and not complete)):
                raise AssertionError((name, result))
            known += 1
    if known != 13 or len(unresolved) != 3:
        raise AssertionError((known, unresolved))
    return dict(hash=fingerprint, original_matches=len(baseline)-len(differences),
                missing_clocks=len(differences), companions=len(differences),
                malformed_claims_rejected=bad_pairs, classifications=known,
                unobservable_request_history=unresolved)


if __name__ == "__main__":
    print(verify())
