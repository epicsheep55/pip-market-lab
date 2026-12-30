"""Twelve fixed public projections. No collector execution or raw records."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[4]
BOUND = "live33/field/evidence50/controls/bounds.py"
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
SCREENS = {i: f"live33/operator/screens/{i}.json" for i in range(17738, 17750)}
SOURCES = {
    BOUND: "247ad32c42cd6c40528b81254ae56703c85c5440a37e982324216766092ce6f1",
    **dict(zip(SCREENS.values(), PINS, strict=True)),
}


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def read(name):
        raw = (ROOT / name).read_bytes()
        require(sha256(raw).hexdigest() == SOURCES[name], name)
        return raw

    read(BOUND)
    bounds = run_path(str(ROOT / BOUND))["bounds"]
    results, omissions, publication, missing_clocks, unassessable = [], [], [], [], []
    requested = reports = failing = skipped = 0
    for cycle, name in SCREENS.items():
        row = json.loads(read(name), parse_float=Decimal)
        c, rc = row["counts"], row["row_counts"]
        require(row["cycle"] == cycle and row["projected"] is True, "projection link")
        require(row["at"] * 1000 <= c["now_ms"], "publication after observation")
        publication.append(row["at"])
        n, matched, complete = c["candidates"], rc.get("matched", 0), c["complete"]
        require(matched + rc.get("unmatched", 0) == n and rc["reference"] == n, "population")
        require(c["reports"] + c["omissions"] == n and row["skipped"] + c["requested"] == n
                and complete + row["failed"] == c["requested"], "partitions")
        if matched != n:
            unassessable.append(cycle)
        if c["omissions"]:
            omissions.append(cycle)
        clocks = {"observed_at", "migration_at", "quote_at", "exit_quote_at"}
        if not clocks.intersection(set(row) | set(c) | set(rc)):
            missing_clocks.append(cycle)
        # The frozen publication uses increment-only counters for positive hits.
        preliminary = rc.get("preliminary", 0)
        half, fresh = rc.get("pair_50", 0), rc.get("fresh_rows", 0)
        require(preliminary <= rc["MACRO_CHIEF"] == 0 and rc["entered"] == rc["approved"] == 0,
                "no mandatory Macro approval or entry")
        joint = bounds(matched, complete, preliminary, half, fresh)
        require(complete == 0 and joint == [0, 0] and row["technical_pass"] is False,
                "unexpected pair, overlap or technical pass")
        results.append(dict(cycle=cycle, matched=matched, complete=complete, preliminary=preliminary,
                            pair_50=half, fresh_rows=fresh, joint=joint))
        requested += c["requested"]
        reports += c["reports"]
        failing += row["failed"]
        skipped += row["skipped"]
    gaps = [b-a for a, b in zip(publication, publication[1:])]
    require(len(gaps) == 11 and min(gaps) > 0, "publication order")
    matched_total = sum(x["matched"] for x in results)
    require((matched_total, reports, requested, failing, skipped) == (31, 30, 9, 9, 22),
            "release totals")
    require(not unassessable and omissions == [17743] and len(missing_clocks) == 12,
            "distinguish slot, safety and source-clock completeness")
    return {
        "checks": checks, "per_cycle": results, "unassessable_slots": unassessable,
        "safety_omission_cycles": omissions, "slots_without_source_clocks": len(missing_clocks),
        "publication_gaps_seconds": [str(gap) for gap in gaps],
        "matched_rows": matched_total, "reports": reports, "requested": requested,
        "failed": failing, "skipped": skipped,
        "possible_joint_rows": [sum(row["joint"][i] for row in results) for i in (0, 1)],
        "decision": "All twelve releases were assessable. None had a completed pair or a Macro YES. No row could meet all three projected conditions.",
        "disproof": "Complete cycle coverage did not mean complete safety reporting. One report was missing in cycle 17743. Publication times cannot establish candidate source ages.",
        "limits": "No original order, independent review, provider dispatch or source timestamps inferred. No market or sale credit.",
        "credit_added": 0,
    }
