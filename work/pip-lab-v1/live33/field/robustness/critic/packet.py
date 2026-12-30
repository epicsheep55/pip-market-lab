"""Independent count bounds from sealed cycle totals only."""
import hashlib
import json
from pathlib import Path


PINS = (
    "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d",
    "6ea466475ed67fa1f19278c999110fe1eaf8bd92121ca56aa69a63e8d24785aa",
    "142c6b1dc9a2117d78457a3296d7d17c905b39394383bbb655369a44ed384f64",
    "5c84844638d96bf53dc2e3aab8cc41e1cdf27efe048f8cdb4f7e1f3bb3ff46dd",
    "be9c1b0024f386f9ee5cd7666bfbb8412f623034fe31725651f50d66e9f5d324",
    "2e0b4574f5a53c83ff79c8e99d61d3b188d1dfa7b749806997cf3457e84788c7",
    "3f3617393a5fbbf985c81e80f6ac290164c378dab0b9ecc5e86023cb423fb4bd",
    "6689964223e8a1f563479a608b2609cad27a31fba2d4cb4c6e0a6a2cb56568f8",
    "a7451e168f4759b6420dfb401093cf0b67525768a8022cedda1d10c515e6b65c",
    "af9adda54722f454ff09a678a9c8b3af422dabab3f9ad7726773b3472bd64a0f",
    "28acfb41f996a761f4bf7cbf3210a81956bb4bd3d2649db57cd76b6213b4de80",
    "4ebc43891f6d154ddedf8682d7545a95001e4b2a93e3b02f488ea2d558e2e8f0",
)


def run():
    screens = Path(__file__).resolve().parents[3] / "operator" / "screens"
    fields = ("cycles", "candidates", "reports", "omissions", "safety", "skipped", "requested", "complete")
    groups = {group: dict.fromkeys(fields, 0) for group in ("full", "incomplete")}
    missing_overlap_cap = 0
    for cycle, digest in zip(range(17738, 17750), PINS, strict=True):
        raw = (screens / f"{cycle}.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest, cycle
        screen = json.loads(raw)
        assert screen["cycle"] == cycle
        c = screen["counts"]
        labels = screen["label_totals"]
        n, reports, omissions = c["candidates"], c["reports"], c["omissions"]
        requested, complete, skipped = c["requested"], c["complete"], screen["skipped"]
        assert 0 < n == reports + omissions == requested + skipped == sum(labels.values())
        assert requested == complete + screen["failed"]
        assert all(type(v) is int and v >= 0 for v in (reports, omissions, requested, complete, skipped, *labels.values()))
        out = groups["full" if reports == n else "incomplete"]
        values = (1, n, reports, omissions, labels.get("safety", 0), skipped, requested, complete)
        for key, value in zip(fields, values, strict=True):
            out[key] += value
        # Upper bound on overlap only. There is no row identity in a screen.
        missing_overlap_cap += min(omissions, skipped)

    total_skipped = sum(group["skipped"] for group in groups.values())
    assert groups["full"]["skipped"] > 0 and missing_overlap_cap < total_skipped
    return dict(groups, max_missing_skips=missing_overlap_cap, min_reported_skips=total_skipped - missing_overlap_cap)
