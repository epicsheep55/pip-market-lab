"""Synthetic projections from pinned guard expressions to the proposed extractor."""

from collections import Counter
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent


def require(test, detail):
    if not test:
        raise ValueError(detail)


def fixture(source, side, phase, reason, split=None):
    identity = dict(cycle=1, slot=1, asset="synthetic_a", pool="synthetic_b",
                    source=source, run=object(), ticket=object())
    scan = dict(identity, reference_only=True, plan_amount=.5, quote_status=f"{side} {reason}",
                quote_coverage=False, quote_full=False, review_at=111, published_at=112, observed_at=113)
    legs = []
    if side == "exit":
        legs.append(dict(identity, side="entry", phase="accepted", at=100, end=101,
                         debit=500000, minimum=17))
    legs.append(dict(identity, side=side, phase=phase, at=102, end=104,
                     debit=17 if legs else 500000))
    if split is not None:
        legs[-1]["split"] = split
    return scan, legs


def check():
    guard = runpy.run_path(str(HERE / "check.py"))
    helper = runpy.run_path(str(HERE.parent / "diagnostic.py"))
    extract = helper["extract"]
    scope, predicates, _, _ = guard["definitions"]()
    malformed = {"bps": None, "candidateSwaps": [{}]}
    cases = [
        (dict(age=9, encoding="gzip", date=10), "age_over_limit", "expired"),
        (dict(encoding="gzip", date=9), "header_invalid", "stale_or_invalid"),
        (dict(date=9, elapsed=-1), "age_over_limit", "expired"),
        (dict(date=-6), "header_invalid", "stale_or_invalid"),
        (dict(age=8, elapsed=1), "transfer_expired", "expired"),
        (dict(date=7, elapsed=1000000001), "transfer_expired", "expired"),
        (dict(date=8, elapsed=-1), "clock_invalid", "stale_or_invalid"),
        (dict(date=7, elapsed=1000000000), "split_refused", "refused"),
    ]
    counts = Counter()
    for values, expected, wanted in cases:
        reason, phase, subtype = guard["exercise"](scope, predicates, step=malformed, **values)
        require(phase == expected, "first failure")
        for source in ("order", "build"):
            for side in ("entry", "exit"):
                detail = None if subtype is None else helper["observe_split"](malformed, True)
                s, legs = fixture(source, side, phase, reason, detail)
                output = extract(s, legs)
                require(output["result"] == wanted and output["stage"] == expected
                        and output["leg"] == side and output["source"] == source, "binding")
                require(output["entry_called"] and output["exit_called"] == (side == "exit")
                        and not output["pair_fresh_at_review"] and not output["fresh_at_observation"],
                        "unexpected leg or pair")
                counts["projections"] += 1
                counts[expected] += 1
                if subtype is None:
                    require(output["split"] == output["hop"] == "unknown", "split data before route")
                    counts["upstream_without_split"] += 1
                    injected = legs[:-1] + [dict(legs[-1], split=("bps_null", "audited"))]
                    require(extract(s, injected) == helper["invalid"](), "accepted injected detail")
                    counts["injected_detail_rejected"] += 1
                    generic = extract(s, legs[:-1] + [dict(legs[-1], phase="request")])
                    require(generic["result"] == "stale_or_invalid" and generic["split"] == "unknown",
                            "unwitnessed expiration")
                    counts["label_only_unresolved"] += 1
                    wrong = dict(s, quote_status=f"{side} unsupported route split")
                else:
                    require((output["split"], output["hop"]) == (subtype, "audited"), "lost detail")
                    wrong = dict(s, quote_status=f"{side} stale or invalid response")
                require(extract(wrong, legs) == helper["invalid"](), "reason contradicts stage")
                counts["contradictions_rejected"] += 1
                if side == "entry":
                    impossible = legs + [dict(legs[0], side="exit", at=105, end=106)]
                    require(extract(s, impossible) == helper["invalid"](), "continued after first failure")
                    counts["post_refusal_exit_rejected"] += 1
    require(counts["projections"] == 32 and counts["upstream_without_split"] == 28,
            "matrix incomplete")
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
