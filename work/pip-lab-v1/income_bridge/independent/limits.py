"""Post-calculation comparison of the same 16 paths per schedule, no new market data."""
import csv
import json
import re

from check import HERE, SCHEDULES, sha, write

receipt = json.loads((HERE / "Receipt.json").read_text(encoding="utf-8"))
for filename, fingerprint in receipt["sha256"].items():
    assert sha(HERE / filename) == fingerprint

with (HERE / "Cases.csv").open(encoding="utf-8", newline="") as file:
    cases = [case for case in csv.DictReader(file) if case["fund"] != "CASH"]
rows = []
for schedule in SCHEDULES:
    subset = [case for case in cases if case["schedule"] == schedule]
    assert len(subset) == 16
    for edge, key in (("printed", "threshold"), ("lower", "low_threshold"), ("higher", "high_threshold")):
        thresholds = [int(case[key]) for case in subset]
        x = max(thresholds)
        trimmed = (x * 9) // 10
        cushion = (x * 10 + 8) // 9
        assert cushion * 9 // 10 >= x and (cushion - 1) * 9 // 10 < x
        assert cushion <= 4000
        saved = 180 * x if schedule != "spend" else 0
        direct = 120 * x if schedule != "save" else 0
        portfolio = 480_000 - direct
        from_cash = min(saved // 15, portfolio // 10)
        rows.append({
            "schedule": schedule, "factors": edge,
            "lowest_common_amount": x, "after_10pct_cut": trimmed,
            "passes_after_cut": sum(t <= trimmed for t in thresholds),
            "lowest_before_10pct_cut": cushion,
            "passes_at_1000": sum(t <= 1000 for t in thresholds),
            "passes_at_900": sum(t <= 900 for t in thresholds),
            "saved_at_common_amount": saved, "direct_at_common_amount": direct,
            "external_total": saved + direct, "portfolio_paid": portfolio,
            "savings_cash_used": from_cash, "net_sales": portfolio - from_cash,
        })
write("Limits.csv", rows)
for link in re.findall(r"\]\(([^)]+)\)", (HERE / "Review.md").read_text(encoding="utf-8")):
    assert (HERE / link).is_file(), link
summary = {name: sha(HERE / name) for name in ("Receipt.json", "Review.md", "Limits.csv", "limits.py")}
(HERE / "LimitsReceipt.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print((HERE / "Limits.csv").read_text(encoding="utf-8"))
