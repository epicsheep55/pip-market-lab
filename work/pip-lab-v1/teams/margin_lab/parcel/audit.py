"""PIP-277. Offline synthetic examples only. Python 3.12, no dependencies."""
import hashlib
import json
import math
import re
import sys
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMIT, DIVISOR = 1728, 139
MATERIAL, SECONDS, HOURLY = F(30, 100), 30, 40
LABOR = F(SECONDS * HOURLY, 3600)
BASE, SMALL, DAMAGE, HIGH = F(3), F(60, 100), F(12, 100), F(260, 100)
OLD, NEW = (16, 12, 10), (16, 12, 9)


def volume(box):
    return math.prod(math.ceil(x) for x in box)


def weight(cube, packed):
    # These examples only use known whole pounds or missing data.
    if packed is None:
        return None
    assert type(packed) is int and 1 <= packed <= 70
    dim = min(70, math.ceil(F(cube, DIVISOR))) if cube > LIMIT else 0
    return max(packed, dim)


def screen(label, old=OLD, new=NEW, pounds=4, *, flat=False, padding=True,
           quoted=True, comparable=True):
    v0, v1 = volume(old), volume(new)
    w0, w1 = weight(v0, pounds), weight(v1, pounds)
    if flat:
        status = "flat contract"
    elif not padding:
        status = "missing protection"
    elif not quoted:
        status = "missing replacement quote"
    elif not comparable:
        status = "different service"
    elif pounds is None:
        status = "missing scale weight"
    elif v0 <= LIMIT:
        status = "already at or below limit"
    elif v1 > LIMIT:
        status = "still above limit"
    elif w1 >= w0:
        status = "no weight reduction"
    else:
        status = "candidate"
    return dict(id=label, packed_lb_each=pounds, cubic_inches=[v0, v1],
                reference_weight_lb=[w0, w1] if not flat and comparable else None,
                status=status, base_difference_usd=3 if status == "candidate" else None)


def figures(difference, damage, count):
    unit = difference - MATERIAL - LABOR - damage
    return dict(invented_difference_usd=f"{difference:.2f}",
                incremental_damage_usd=f"{damage:.2f}",
                exact_unit_usd=str(unit), unit_usd=f"{unit:.2f}",
                all_candidates_usd=f"{unit * count:.2f}",
                positive_contribution=unit > 0)


def digest(name):
    return hashlib.sha256((HERE / name).read_bytes()).hexdigest()


def calculate():
    rows = [
        screen("A"), screen("B", (15, 12, 10), (15, 12, 9), 6),
        screen("C", pounds=13), screen("D", flat=True),
        screen("E", padding=False), screen("F", quoted=False),
        screen("G", NEW, (16, 12, 8)), screen("H", (16, 12, 11), OLD),
        screen("I", comparable=False), screen("J", pounds=None),
    ]
    checks = [screen("tie", pounds=14), screen("heavier", pounds=15),
              screen("rounded height", new=(16, 12, 9.1))]
    candidates = [r["id"] for r in rows if r["status"] == "candidate"]
    cases = dict(base=figures(BASE, DAMAGE, len(candidates)),
                 smaller_difference=figures(SMALL, DAMAGE, len(candidates)),
                 higher_damage=figures(BASE, HIGH, len(candidates)))
    assert candidates == ["A", "B", "C"]
    assert [r["reference_weight_lb"] for r in rows[:3]] == [[14, 4], [13, 6], [14, 13]]
    assert [r["reference_weight_lb"] for r in checks] == [[14, 14], [15, 15], [14, 14]]
    assert all(r["status"] != "candidate" for r in checks)
    assert all(r["base_difference_usd"] is None for r in rows[3:])
    assert [r["all_candidates_usd"] for r in cases.values()] == ["6.74", "-0.46", "-0.70"]
    assert F(75, 100) < MATERIAL + LABOR + DAMAGE < F(76, 100)
    return {
        "run": "PIP-277 Parcel 1, 2026-12-29 UTC",
        "scope": "Fictitious cases, never a shop frequency estimate. All dollar inputs invented.",
        "source_and_code_sha256": {p: digest(p) for p in ("Plan.md", "Rules.md", "audit.py")},
        "rule": {"over_cubic_inches": LIMIT, "divisor": DIVISOR, "rounding": "ceil each side and dimensional lb"},
        "material_delta_usd": "0.30", "labor_seconds": SECONDS, "labor_usd_per_hour": HOURLY,
        "labor_delta_exact_usd": str(LABOR),
        "base_break_even_exact_difference_usd": str(MATERIAL + LABOR + DAMAGE),
        "unchanged_incremental_contribution_usd": 0,
        "synthetic_cases": rows, "candidate_ids": candidates,
        "controls_excluded_from_results": checks,
        "same_candidates_if_changed": cases,
        "real_quotes": 0, "observed_shipments": 0, "measured_savings_usd": None,
        "portfolio_impact_usd": 0,
    }


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 without -O.")
    data = (json.dumps(calculate(), indent=2) + "\n").encode("utf-8")
    result = HERE / "Results.json"
    if sys.argv[1:] == ["--create"]:
        with result.open("xb") as f:
            f.write(data)
    elif sys.argv[1:]:
        raise SystemExit("Use no arguments to verify or --create only for a new run.")
    assert result.read_bytes() == data, "Result or input differs from frozen run."
    if not sys.argv[1:]:
        for name in ("Rules.md", "Review.md"):
            links = re.findall(r"\]\(([^)]+)\)", (HERE / name).read_text(encoding="utf-8-sig"))
            for link in links:
                if not link.startswith("https://"):
                    assert (HERE / link).is_file(), link
    print("Matched 10 cases, 3 separate controls, 3 economic scenarios and frozen hashes.")
