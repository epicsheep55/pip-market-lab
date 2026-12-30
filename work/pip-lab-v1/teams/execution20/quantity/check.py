"""Run from any directory with Python 3.12 and -I -S -B. No application imports."""

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from collections import Counter


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("synthetic_inventory", HERE / "ledger.py")
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)


def report(key="s1", kind="fill", requested=1000, filled=1000):
    return {"id": key, "kind": kind, "requested": requested, "filled": filled}


def check():
    counts = Counter()

    def expect(group, acquired, history, remaining=None, reason=None):
        if reason is None:
            expected = {
                "status": "closed" if remaining == 0 else "open",
                "remaining": remaining,
                "sold": acquired - remaining,
                "reason": "inventory_exhausted" if remaining == 0 else "units_remaining",
            }
        else:
            expected = {"status": "unknown", "remaining": None, "sold": None, "reason": reason}
        result = ledger.reconcile(acquired, history)
        if result != expected or any(type(result[k]) is not type(v) for k, v in expected.items()):
            raise AssertionError((group, acquired, history, result, expected))
        counts[group] += 1
        return result

    # These are independent exit requests. The quoted minimum is below the acquisition.
    quote = report("q", "quote", 900, 0)
    refused = report("r", "refused", 1000, 0)
    first = report("s1", "fill", 1000, 400)
    final = report("s2", "fill", 600, 600)
    missing = report("u", "unknown", 600, None)
    snapshots = [
        ("acquired", [], 1000),
        ("quote_only", [quote], 1000),
        ("refusal", [quote, refused], 1000),
        ("partial_sale", [quote, refused, first], 600),
        ("remaining_sale", [quote, refused, first, final], 0),
        ("all_in_one", [report()], 0),
        ("smaller_request_filled", [report(requested=900, filled=900)], 100),
    ]
    examples = {
        name: expect("examples", 1000, events, remaining)
        for name, events, remaining in snapshots
    }
    examples["unresolved_after_partial"] = expect(
        "examples", 1000, [first, missing], reason="unresolved_exit"
    )
    expect("ambiguity", 1000, [first, missing, final], reason="unresolved_exit")
    expect("ambiguity", 1000, [first, first], reason="duplicate_id")
    expect("ambiguity", 1000, [first, final | {"id": "s1"}], reason="duplicate_id")
    expect("ambiguity", 1000, [quote, report("q")], reason="duplicate_id")
    expect("ambiguity", 1000, [first, report("s2")], reason="request_exceeds_inventory")
    expect("ambiguity", 1000, [report(), quote], reason="request_exceeds_inventory")
    expect("ambiguity", 1000, [report(requested=399, filled=400)], reason="fill_exceeds_request")
    for kind in ("refused", "quote", "unknown"):
        expect("ambiguity", 1000, [report(kind=kind, filled=1)], reason="conflicting_report")
    expect("ambiguity", 1000, [report(kind="unknown", filled=0)], reason="conflicting_report")

    # No equality coercion between raw unit counts, booleans, strings or floats.
    for bad in (None, 0, -1, 1000.0, "1000", True, False, []):
        expect("schema", bad, [], reason="invalid_acquired")
        expect("schema", 1000, [report(requested=bad)], reason="invalid_request")
        expect("schema", 1000, [report(filled=bad)],
               reason="nonpositive_fill" if type(bad) is int else "invalid_filled")
    for bad in (None, False, 0.0, "0"):
        for kind in ("quote", "refused"):
            expect("schema", 1000, [report(kind=kind, filled=bad)], reason="invalid_filled")
    for bad in (None, False, 1, " ", "x ", " x", "", []):
        expect("schema", 1000, [report(key=bad)], reason="invalid_id")
    for bad in (None, 0, "sell", "FILL", []):
        expect("schema", 1000, [report(kind=bad)], reason="invalid_kind")
    for bad in (None, "s1", {}, False):
        expect("schema", 1000, bad, reason="invalid_history")
    for bad in (None, [], report() | {"settled": False}, {}):
        expect("schema", 1000, [bad], reason="invalid_fields")
    for key in report():
        bad = report()
        del bad[key]
        expect("schema", 1000, [bad], reason="invalid_fields")

    large = 2**53 + 1
    one_left = report("big", "fill", large, large - 1)
    expect("integer_precision", large, (one_left,), 1)
    expect("integer_precision", large, (one_left, report("last", "fill", 1, 1)), 0)
    expect("integer_precision", large, [report(requested=large - 1, filled=large)],
           reason="fill_exceeds_request")

    # A cut at coordinate i means i units have left, irrespective of order count.
    # This oracle calculates balances directly from cut positions, not the ledger.
    for size in range(1, 11):
        for mask in range(1 << (size - 1)):
            cuts = [0] + [i for i in range(1, size) if mask & (1 << (i - 1))] + [size]
            history = []
            for left, right in zip(cuts, cuts[1:]):
                event = report(str(left), "fill", size - left, right - left)
                history.append(event)
                expect("complete_splits" if right == size else "proper_prefixes",
                       size, history, size - right)
            expect("replayed_last", size, [*history, history[-1]], reason="duplicate_id")
            over = history[-1] | {"filled": history[-1]["filled"] + 1}
            expect("excess_last", size, [*history[:-1], over], reason="fill_exceeds_request")
            unresolved = history[-1] | {"filled": None, "kind": "unknown"}
            expect("unresolved_last", size, [*history[:-1], unresolved], reason="unresolved_exit")

    if counts["complete_splits"] != 1023 or counts["proper_prefixes"] != 4097:
        raise AssertionError(counts)
    return {
        "scope": "PIP-162 synthetic single-lot quantity checks only",
        "acquired_units_for_examples": 1000,
        "examples": examples,
        "passing_checks": sum(counts.values()),
        "groups": dict(counts),
        "sha256": {
            name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in ("Scope.md", "ledger.py", "check.py")
        },
    }


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--record"]):
        raise SystemExit("Use no argument to verify, or --record once for the initial receipt")
    data = check()
    rendered = json.dumps(data, sort_keys=True, indent=2) + "\n"
    receipt = HERE / "Checks.json"
    if sys.argv[1:]:
        with receipt.open("x", encoding="utf-8", newline="\n") as output:
            output.write(rendered)
    if receipt.read_bytes() != rendered.encode("utf-8"):
        raise SystemExit("Receipt mismatch. Preserve the original and inspect the revised run.")
    print(f'{data["passing_checks"]} checks matched the quantity receipt.')
