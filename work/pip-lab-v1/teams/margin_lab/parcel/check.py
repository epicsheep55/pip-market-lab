"""Reconstruct the small audit from the frozen table, with no model imports."""
from decimal import Decimal as D, ROUND_CEILING
import json
from pathlib import Path
import re

here = Path(__file__).resolve().parent
plan = (here / "Plan.md").read_text(encoding="utf-8-sig")
result = json.loads((here / "Results.json").read_text(encoding="utf-8"))
raw = [s.strip("| ").split(" | ") for s in plan.splitlines() if re.match(r"^\| [A-J] \|", s)]
assert len(raw) == 10
assert [r["id"] for r in result["synthetic_cases"]] == list("ABCDEFGHIJ")
allow = []
for (name, dims, actual, exception), row in zip(raw, result["synthetic_cases"], strict=True):
    assert name == row["id"]
    if dims == "Same as A":
        dims = raw[0][1]
    a,b,c,d,e,f = map(int, re.findall(r"\d+", dims))
    before, after = a*b*c, d*e*f
    assert [before, after] == row["cubic_inches"]
    scale = int(actual) if actual.isdigit() else None
    assert scale == row["packed_lb_each"]
    if name in "DI":
        assert row["reference_weight_lb"] is None
        continue
    if scale is None:
        assert row["reference_weight_lb"] == [None, None]
        continue
    bounds = [max(scale, int((D(v) / 139).to_integral_value(ROUND_CEILING))) if v > 12**3
              else scale for v in [before, after]]
    assert bounds == row["reference_weight_lb"]
    if exception in {"None", "Heavy"} and before > 12**3 >= after and bounds[0] > bounds[1]:
        allow.append(name)
assert allow == result["candidate_ids"] == list("ABC")
for row in result["synthetic_cases"]:
    assert (row["id"] in allow) == (row["status"] == "candidate")
    assert row["base_difference_usd"] == (3 if row["id"] in allow else None)
assert [r["status"] for r in result["controls_excluded_from_results"]] == [
    "no weight reduction", "no weight reduction", "still above limit"]

# Sum all three changes in cents first. The combined labor is 90 s = $1.
for k, discount, damage in [("base", 300, 12), ("smaller_difference", 60, 12),
                             ("higher_damage", 300, 260)]:
    subtotal = len(allow) * (discount - 30 - damage) - 100
    case = result["same_candidates_if_changed"][k]
    assert int(100 * D(case["all_candidates_usd"])) == subtotal
    assert case["positive_contribution"] == (subtotal > 0)
    assert D(case["unit_usd"]) == (D(subtotal) / 300).quantize(D("0.01"))
    numerator, denominator = map(int, case["exact_unit_usd"].split("/"))
    assert numerator * 300 == denominator * subtotal
assert result["real_quotes"] == result["observed_shipments"] == result["portfolio_impact_usd"] == 0
assert result["measured_savings_usd"] is None
print("Table dimensions, case membership, weights, control outcomes and cent totals agree.")
