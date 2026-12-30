"""Abstract evidence collision only. No app imports, data, transaction or RPC format."""
import hashlib
import itertools
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PINS = {
    "Plan.md": "8f0be2c146ec557b91b99448b706c018f033ed2c2a0dce56c8008c40702e8a19",
    "Interfaces.json": "275290c7ff3948827255e8fac4e9da6c3c163b882206310acf84075ddf123c2d",
}
COPIES = ("sol_notice/v5/scratch", "pool_proof/review/scratch")
REFERENCE = {
    "live/preflight.py": "b761bd276984e06fe69e734feca33293657b6b89273d1d5956fad63475851730",
    "live/routes.py": "28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
    "live/rpc.py": "ca7a7773e53aa8361a987050982ef2a3810452b8d3dd48348bab542c3c35cca0",
    "tests/test_routes.py": "a09108d4c0774861fefa989e05431b99e41ef46ad4cd9a6773ac3f99cdd3197f",
}
Q = "buy_exact_quote_in_v2"
B = "buy_v2"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exercise():
    for name, pinned in PINS.items():
        assert sha(HERE / name) == pinned, name
    for folder, name in itertools.product(COPIES, REFERENCE):
        assert sha(LAB / folder / name) == REFERENCE[name], (folder, name)
    public = json.loads((HERE / "Interfaces.json").read_bytes())
    assert public["pump_swap_accounts_full_ordered_descriptor_arrays_equal"]
    assert public["pump_swap_discriminators_distinct"]
    assert public["same_named_discriminators_equal_across_programs"] == {B: True, Q: True}
    buys = public["pump_swap_buys"]
    assert {v["accounts"] for v in buys.values()} == {17}
    assert {v["tracker_position_one_based"] for v in buys.values()} == {13}
    assert all(v["discriminator_bytes"] == 8 and not v["declares_return"] for v in buys.values())

    # Unitless, abstract outcomes satisfying the two documented argument inequalities.
    # These inequalities alone are not an AMM model or proof of real reachability.
    pairs = set(itertools.product(range(1, 6), repeat=2))
    possible = {
        B: {(q, b) for q, b in pairs if b == 2 and q <= 4},
        Q: {(q, b) for q, b in pairs if q == 4 and b >= 2},
    }
    overlap = possible[B] & possible[Q]
    assert overlap == {(4, 2)}
    assert possible[B] - possible[Q] and possible[Q] - possible[B]
    # Grant the observer route class and both realized amounts, even though the
    # refusal itself reveals less. No operational or probability claim is made.
    colliding = []
    for route, note in itertools.product(("direct", "bridged"),
                                         ("prior_missing", "prior_header", "net_gain", "unchanged")):
        views = {v: {(route, note, buys[v]["accounts"], buys[v]["tracker_position_one_based"], q, b)
                     for q, b in possible[v]} for v in buys}
        assert len(views[B] & views[Q]) == 1
        colliding.append([route, note])

    # Synthetic observations stand for independent recognition by a trusted
    # interpreter. No public key, discriminator, message or instruction is encoded.
    tests = {
        "no_observation": ([], None),
        "base_variant_alone": ([("pool", "matched", B)], B),
        "quote_variant_alone": ([("pool", "matched", Q)], Q),
        "same_name_other_program": ([("curve", "matched", Q)], None),
        "same_selector_unknown_program": ([("unknown", "matched", B)], None),
        "wrong_leg": ([("pool", "other", Q)], None),
        "unbound_name_in_log": ([("unknown", "unknown", Q)], None),
        "event_family_only": ([("pool", "matched", "BuyEvent")], None),
        "different_purchase_family": ([("pool", "matched", "multi_hop_swap")], None),
        "two_calls": ([("pool", "matched", Q), ("pool", "matched", B)], None),
        "repeated_call": ([("pool", "matched", Q)] * 2, None),
    }
    controls = {}
    for name, (signals, expected) in tests.items():
        conclusion = None
        if len(signals) == 1:
            family, role, label = signals[0]
            if family == "pool" and role == "matched" and label in buys:
                conclusion = label
        assert conclusion == expected, name
        controls[name] = conclusion or "no unique target v2 invocation"
    return {"scope": "Synthetic observation model only. No runtime dispatch or payment inferred.",
            "inputs": PINS, "copies": COPIES, "identical_files_by_sha256": REFERENCE,
            "checker": sha(Path(__file__)), "abstract_outcome_pairs": len(pairs),
            "pairs_per_hypothesis": {k: len(v) for k, v in possible.items()},
            "common_quote_and_base_pair": sorted(overlap),
            "overlap_by_route_and_note": colliding, "interpretation_controls": controls}


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Python 3.12 with assertions is required")
    result = exercise()
    output = HERE / "Evidence.json"
    encoded = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")
    if sys.argv[1:] == ["--record"]:
        with output.open("xb") as f:
            f.write(encoded)
    elif sys.argv[1:]:
        raise RuntimeError("Unknown argument")
    assert output.read_bytes() == encoded
    print(len(result["overlap_by_route_and_note"]), "overlap classes and",
          len(result["interpretation_controls"]), "isolated controls")
    print("Evidence.json SHA-256", sha(output))
