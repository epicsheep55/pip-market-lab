"""PIP-277. Offline only. Write a new receipt once with --record, otherwise compare."""
import hashlib
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FROZEN = {
    "Plan.md": "18baca4edfba3ea1c9dbfa1771abb3f3614552f5167f2525eaa6e045105afe65",
    "Cases.json": "4fa1c08d54cf87520d8f0ac410d0877dfe06fc27a47ce5dd3c3ed253213ea930",
}


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
require({name: digest(name) for name in FROZEN} == FROZEN, "Frozen input changed")
data = json.loads((ROOT / "Cases.json").read_text(encoding="utf-8"))
attempts = [dict(zip(data["attempt_columns"], row, strict=True)) for row in data["attempts"]]
require([x["id"] for x in attempts] == [f"{i:02}" for i in range(1, 21)], "Attempt IDs")
usd = data["usd"]
kept = usd["price"] - usd["landed"] - usd["outbound_and_pack"] - usd["processing"]
refunded = kept - usd["price"] - usd["reverse"] + usd["salvage"]
require((kept, refunded) == (27, -35), "Unit contribution")


def evidence(model, edition, cover):
    if not model or not edition:
        return "incomplete"
    records = [(status, fits) for m, e, c, status, fits in data["evidence"]
               if (model, edition, cover) == (m, e, c)]
    if not records:
        return "absent"
    if len(records) != 1:
        return "conflict"
    status, fits = records[0]
    return ("yes" if fits else "no") if status == "current" else status


def decide(model, edition, requested, alternative_in_stock, alternative_usd, response):
    """Only stated inputs. No outcome or hidden thickness can enter a decision."""
    verdict = evidence(model, edition, requested)
    if verdict == "yes":
        if response == "continue":
            return "original", None, requested
        return "abandon", None, None
    if verdict != "no":
        return "hold_" + verdict, None, None
    other = {"A": "B", "B": "A"}[requested]
    if evidence(model, edition, other) != "yes":
        return "block_unconfirmed_alternative", None, None
    if not alternative_in_stock or alternative_usd != usd["price"]:
        return ("block_price" if alternative_in_stock else "block_stock"), None, None
    if response != "choose " + other:
        return ("block_no_reply" if response is None else "block_declined"), other, None
    return "substitution", other, other


def score(cover, mm, other_return):
    if cover is None:
        return "no_purchase", 0
    if mm is None:
        return "unknown", None
    low, high = data["thickness_range_mm"][cover]
    if not low <= mm <= high:
        return "fit_refund", refunded
    if cover == other_return:
        return "other_refund", refunded
    return "kept", kept


def run():
    rows = []
    for case in attempts:
        action, offer, shipped = decide(**{k: case[k] for k in data["attempt_columns"][1:7]})
        requested = case["requested"]
        base, old = score(requested, case["hidden_mm"], case["other_return_cover"])
        checked, new = score(shipped, case["hidden_mm"], case["other_return_cover"])
        require(checked not in ("fit_refund", "unknown"), "Incompatible or unknown shipment")
        if offer:
            require(case["alternative_in_stock"] and case["alternative_usd"] == 60, "Bad offer")
            require(base == "fit_refund", "Offered a change without a demonstrated mismatch")
            require(score(offer, case["hidden_mm"], None)[0] == "kept", "Incompatible offer")
        if shipped and shipped != requested:
            require(shipped == offer and case["response"] == "choose " + shipped, "Silent change")
        rows.append(dict(id=case["id"], requested=requested, action=action, offered=offer,
                         shipped=shipped, vague=base, lookup=checked, vague_usd=old, lookup_usd=new,
                         delta_usd=None if old is None else new - old))

    paired = [r for r in rows if r["delta_usd"] is not None]
    missing = [r["id"] for r in rows if r["delta_usd"] is None]
    holds = [r for r in rows if r["action"].startswith("hold_")]
    excluded = [r["id"] for r in holds if r["vague"] == "kept"]
    friction = [r["id"] for r in rows if r["action"] == "abandon" and r["vague"] == "kept"]
    old = sum(r["vague_usd"] for r in paired)
    new = sum(r["lookup_usd"] for r in paired)
    diff = new - old
    require(diff == sum(r["delta_usd"] for r in paired), "Paired ledger")
    require(all(r["lookup"] == "no_purchase" for r in rows if r["id"] in missing), "Unknown sale")
    possibilities = [diff - sum(b) for b in product([kept, refunded], repeat=len(missing))]
    overhead = len(rows) * usd["trial_cost_per_attempt"]
    self_corrected = sum(r["vague_usd"] for r in paired if r["vague"] != "fit_refund")
    fault = attempts[4]
    wrong_input = evidence(fault["model"], "Slim", fault["requested"])
    require(wrong_input == "yes" and rows[4]["vague"] == "fit_refund", "Fault case")
    # Guard against consent bugs even when stock, price and response change together.
    checks = 0
    for stock, price, response in product([True, False], [55, 60, 65, None],
                                          [None, "continue", "decline", "choose A", "choose B"]):
        _, offered, shipped = decide("M1", "Thick", "A", stock, price, response)
        valid_offer = stock and price == 60
        require(offered == ("B" if valid_offer else None), "Invalid stock or price")
        require(shipped == ("B" if valid_offer and response == "choose B" else None), "Consent")
        checks += 1
    return {
        "design": data["design"], "frozen_utc": "2026-12-29T00:27:22Z",
        "sha256": {**FROZEN, "Verify.py": digest("Verify.py")},
        "unit_usd": {"kept": kept, "refunded": refunded, "no_purchase": 0},
        "counts": {"attempts": len(rows), "paired": len(paired),
                   "vague": Counter(r["vague"] for r in rows), "lookup": Counter(r["lookup"] for r in rows),
                   "action": Counter(r["action"] for r in rows), "offers": sum(bool(r["offered"]) for r in rows),
                   "consent_guard_checks_outside_sample": checks},
        "ids": {"held": [r["id"] for r in holds], "compatible_excluded": excluded,
                "abandoned_compatible": friction, "unknown_baseline": missing},
        "paired_usd": {"vague": old, "lookup": new, "change": diff,
                       "without_one_largest_gain": diff - max(r["delta_usd"] for r in paired)},
        "all_attempts_usd": {"change_bounds_before_cost": [min(possibilities), max(possibilities)],
                             "break_even_cost_per_attempt_bounds": [min(possibilities) / len(rows),
                                                                    max(possibilities) / len(rows)],
                             "trial_cost": overhead,
                             "change_bounds_after_cost": [min(possibilities) - overhead, max(possibilities) - overhead]},
        "challenges": {
            "vague_self_correction": {"paired_vague_usd": self_corrected, "paired_change_usd": new - self_corrected,
                                      "all_attempt_change_bounds_usd": [min(possibilities) + old - self_corrected,
                                                                        max(possibilities) + old - self_corrected]},
            "incorrect_edition": {"id": fault["id"], "entered": "Slim", "verdict": wrong_input,
                                  "actual_fit": False, "scope": "False clearance only. No purchase imputed."}
        },
        "attempts": rows,
    }


result = run()
output = json.dumps(result, indent=2, ensure_ascii=True) + "\n"
path = ROOT / "Results.json"
if sys.argv[1:] == ["--record"]:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(output)
else:
    require(len(sys.argv) == 1, "Use no arguments for offline verification")
require(path.read_bytes() == output.encode(), "Results differ")
print("Verified", result["design"], digest("Results.json"))
print(json.dumps({k: v for k, v in result.items() if k not in ("attempts", "sha256")}, indent=2))
