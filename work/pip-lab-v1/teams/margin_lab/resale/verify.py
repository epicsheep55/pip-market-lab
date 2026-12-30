"""Separate, count-based check of the synthetic receipt without importing audit.py."""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys


root = Path(__file__).resolve().parent
assert sys.version_info[:2] == (3, 12) and not sys.flags.optimize
record = json.loads((root / "Results.json").read_text(encoding="utf-8"))
assert record["days"] == [0, 14, 30, 45]
assert record["all_liquidated_day_0"] == 72
for file in ["Plan.md", "audit.py", "verify.py"]:
    assert sha256((root / file).read_bytes()).hexdigest() == record["file_sha256"][file]
grades = ["pass"] * 7 + ["missing_component"] * 2 + [
    "function_sticks", "cosmetic_reject", "function_unknown"
]
assert [x["grade"] for x in record["items"].values()] == grades

# By unit, K=kept, D=kept and displaced, T=returned twice, U=unsold, R=rejected.
code = {"K": "kept", "D": "displaced", "T": "second_return", "U": "no_buyer", "R": "reject"}
cases = {
    "illustration": "KKKDUUU", "one_less_buyer": "UKKDUUU",
    "additional_displacement": "DKKDUUU", "repeat_return": "TKKDUUU",
    "no_buyers": "UUUUUUU", "slower_grading": "KKKDUUU",
}
assert set(cases) == set(record["cases"])
ids = [f"{i:02}" for i in range(1, 13)]
assert list(record["items"]) == ids
for name, outcomes in cases.items():
    row = record["cases"][name]
    assert list(row["by_id"]) == ids
    minutes = 72 if name == "slower_grading" else 36
    n, d, t, u = (outcomes.count(v) for v in "KDTU")
    k = n + d
    assert row["kept_including_displaced"] == k and row["displaced"] == d
    assert row["second_returns"] == t and row["no_buyer"] == u and row["rejected"] == 5
    assert row["liquidated"] == 12 - k == 5 + u + t
    assert row["grading_minutes"] == minutes and row["time_value"] == minutes * 40 // 60
    assert row["lost_contribution"] == 27 * d and row["reserve"] == 2 * k
    delta = k * 14 - d * 27 - minutes * 40 // 60 - t * 23
    assert row["delta"] == delta and row["beats_liquidation"] == (delta > 0)
    assert row["recovery_after_modeled_costs"] == 72 + delta
    direct = [30, 30 - 14 * (k+t), 30 - 14 * (k+t) + u * 6, 72 + 16 * k - 23 * t]
    assert row["cumulative_direct_cash"] == direct
    assert row["max_shortfall_vs_liquidation"] == 72 - min(direct)
    for key, state in zip(ids, outcomes + "RRRRR", strict=True):
        line = row["by_id"][key]
        assert line["outcome"] == code[state]
        assert line["delta"] == {"K": 14, "D": -13, "T": -23, "U": 0, "R": 0}[state] - minutes // 18
        assert line["reserve"] == 2 * (state in "KD")
        assert line["lost_contribution"] == 27 * (state == "D")
        assert line["cash_flows"] == [
            6 * (state == "R"), -14 * (state in "KDT"), 6 * (state == "U"),
            36 * (state in "KD") - 3 * (state == "T")
        ]
assert record["min_kept_by_displacement_count_no_second_returns"] == {
    str(i): (24 + 27 * i) // 14 + 1 for i in (0, 1)
}
assert record["extra_cost_to_reach_parity"] == 4 * 14 - 27 - 24
print("Checked all 12 grades, 72 item dispositions across 6 scenarios, cash timing and thresholds.")
review = root / "Review.md"
if review.exists():
    links = re.findall(r"\]\(([^)]+)\)", review.read_text(encoding="utf-8"))
    expected_external = {
        "https://sell.amazon.com/blog/announcements/fba-sell-as-used",
        "https://www.bestbuy.com/site/buying-guides/outlet-buying-guide/pcmcat748300448284.c?id=pcmcat748300448284",
    }
    assert {link for link in links if link.startswith("https://")} == expected_external
    internal = [link for link in links if not link.startswith("https://")]
    assert {"Plan.md", "Results.json", "audit.py", "verify.py"} <= set(internal)
    assert all((root / link).is_file() for link in internal)
    print("Checked local evidence links and matched the two public source URLs reviewed separately.")
