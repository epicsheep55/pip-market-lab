"""First receipt and historical contrasts only. Never reads subsequent cycles."""
from hashlib import sha256
import json
from pathlib import Path

OP = Path(__file__).resolve().parents[3] / "operator"
PINS = {
    "Memory.json": "95c4678fcb4af847b5260bc0bef75b761a8a0db51c3746fe9e2c7d45c58f1574",
    "BaselineScans.json": "43823076391cdcb40f97da601a71d77bac54703400852c75d3be89cc7cfed0b9",
    "First.json": "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "screens/17738.json": "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d",
}


def read(name):
    raw = (OP / name).read_bytes()
    if sha256(raw).hexdigest() != PINS[name]:
        raise ValueError("Changed input " + name)
    return json.loads(raw)


def attributable(n):
    """Outer bounds for attribution among retained review rows only."""
    if type(n) is not int or n < 0:
        raise ValueError("Expected a measured nonnegative row count")
    return {"rows": [0, n], "share": [0, 1] if n else None}


def hypothetical(n, switch):
    """Toy priority choices on anonymous ranks. No actual policy assumed."""
    if not 0 <= switch <= n:
        raise ValueError("Invalid overlap")
    ranks = range(2 * n)
    # Equal numbers demoted, different positions relative to the cutoff.
    demoted = set(range(switch)) | set(range(n + switch, 2 * n))
    earlier = set(sorted(ranks, key=demoted.__contains__)[:n])
    later = set(ranks[:n])
    return (len(demoted), len(earlier), len(later)), len(later - earlier)


def verify():
    history = read("Memory.json")
    assert all(history[k] is True for k in (
        "input_matches", "count_claim_matches", "new_writes_claim_matches",
        "write_claim_verified"))
    counts, overlap = history["counts"], history["repeat_overlap"]
    assert counts["reference_reviews"] == 345
    assert counts["timeout"] == counts["timeout_vetoed"] == sum(overlap.values()) == 307
    assert overlap == dict(old_only=222, new_only=0, both=5, neither=80)
    for version, one, total, hints in (("old", 222, 227, 282), ("new", 0, 5, 8)):
        key = version + "_new_"
        assert counts[key+"repeat"] == history["corrected"][key+"repeat"] == total == one + overlap["both"]
        assert counts[key+"hint"] == history["corrected"][key+"hint"] == hints
    assert not any(history["same_timestamp"].values())
    assert history["staged_repeats"] == dict(explicit_adverse=5, other_constraints_only=0, unexplained=0)
    outage, recovered = read("BaselineScans.json")["before"]
    keys = ("cycle", "candidates", "reports", "timeout", "requested", "pairs", "skipped")
    assert tuple(outage[k] for k in keys) == (17664, 3, 0, 3, 0, 0, 3)
    assert tuple(recovered[k] for k in keys) == (17683, 2, 2, 0, 1, 1, 1)
    assert recovered["vetoed"] == 2
    first, screen = read("First.json"), read("screens/17738.json")
    assert first["cycle"] == screen["cycle"] == 17738 == recovered["cycle"] + 55
    assert outage["at"] < recovered["at"] < first["published"] == screen["at"] <= first["at"]
    for key in ("skipped", "failed"):
        assert first[key] == screen[key]
    assert screen["row_counts"]["approved"] == first["approved"]
    common = lambda row: {k: v for k, v in row["counts"].items() if k != "now_ms"}
    assert common(first) == common(screen)
    observed = common(first)
    n = screen["row_counts"]["matched"]
    assert n == observed["candidates"] == observed["reports"] == first["skipped"] == first["vetoed"] == 3
    assert observed["requested"] == observed["complete"] == first["approved"] == 0
    assert screen["label_totals"] == {"safety": 3}
    assert screen["state"] == "safety_skipped" and first["vote_counts"] == [12] * n
    worlds = [hypothetical(n, switched) for switched in range(n + 1)]
    assert {totals for totals, _ in worlds} == {(n, n, n)}
    assert [delta for _, delta in worlds] == list(range(n + 1))
    assert attributable(0) == {"rows": [0, 0], "share": None}
    return dict(historical_repeat_overlap=overlap, cycles_since_prior_recovery=55,
                retained_first=attributable(n), hypothetical_switched=[w[1] for w in worlds],
                observed_checks=observed["requested"], observed_pairs=observed["complete"])


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
