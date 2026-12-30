"""Reproduce a frozen synthetic twelve-return example with integer USD arithmetic."""

from collections import Counter
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PLAN_HASH = "48c7e69da7181c9ef83f5a1a27748926e032fc6649a0c660c04a052a4faacee6"
TERMS = {
    "liquidation": 6, "resale": 36, "delivery": 9, "processing": 2,
    "handling": 3, "reserve": 2, "hourly_time": 40, "lost_contribution": 27,
    "second_return_freight": 9,
}
ITEMS = {
    f"{i:02}": {
        "complete": i not in {8, 9},
        "function": {10: "sticks", 12: "unknown"}.get(i, "confirmed"),
        "cosmetic_pass": i != 11,
    } for i in range(1, 13)
}
BUYERS = {"01": "kept", "02": "kept", "03": "kept", "04": "displaced"}
SCHEDULE = [0, 14, 30, 45]


def grade(item):
    if not item["complete"]:
        return "missing_component"
    if item["function"] != "confirmed":
        return "function_" + item["function"]
    if not item["cosmetic_pass"]:
        return "cosmetic_reject"
    return "pass"


def evaluate(buyers, minutes=3):
    """Use the condition screen before looking at the assumed later outcome."""
    t = TERMS
    grade_cost, remainder = divmod(minutes * t["hourly_time"], 60)
    assert remainder == 0
    by_id = {}
    assert buyers.keys() <= ITEMS.keys()
    for key, item in ITEMS.items():
        outcome = "reject"
        if grade(item) == "pass":
            outcome = buyers.get(key, "no_buyer")
        else:
            assert key not in buyers
        flows = [0] * len(SCHEDULE)
        reserve = displacement = 0
        if outcome == "reject":
            flows[0] = t["liquidation"]
        elif outcome == "no_buyer":
            flows[2] = t["liquidation"]
        else:
            flows[1] = -(t["delivery"] + t["processing"] + t["handling"])
            if outcome == "second_return":
                flows[3] = t["liquidation"] - t["second_return_freight"]
            else:
                assert outcome in {"kept", "displaced"}
                flows[3] = t["resale"]
                reserve = t["reserve"]
                if outcome == "displaced":
                    displacement = t["lost_contribution"]
        by_id[key] = {
            "outcome": outcome, "cash_flows": flows,
            "reserve": reserve, "lost_contribution": displacement,
            "delta": sum(flows) - reserve - displacement - grade_cost - t["liquidation"],
        }
    rows = list(by_id.values())
    counts = Counter(row["outcome"] for row in rows)
    cumulative = list(accumulate(map(sum, zip(*(r["cash_flows"] for r in rows)))))
    benchmark = len(rows) * t["liquidation"]
    delta = sum(row["delta"] for row in rows)
    return {
        "grading_minutes": len(rows) * minutes, "time_value": len(rows) * grade_cost,
        "kept_including_displaced": counts["kept"] + counts["displaced"],
        "displaced": counts["displaced"], "second_returns": counts["second_return"],
        "rejected": counts["reject"], "no_buyer": counts["no_buyer"],
        "liquidated": counts["reject"] + counts["no_buyer"] + counts["second_return"],
        "cumulative_direct_cash": cumulative,
        "max_shortfall_vs_liquidation": benchmark - min(cumulative),
        "reserve": sum(row["reserve"] for row in rows),
        "lost_contribution": sum(row["lost_contribution"] for row in rows),
        "recovery_after_modeled_costs": benchmark + delta, "delta": delta,
        "beats_liquidation": delta > 0,
        "by_id": by_id,
    }


def build():
    assert sha256((HERE / "Plan.md").read_bytes()).hexdigest() == PLAN_HASH
    ordinary = evaluate(BUYERS)
    eligible = [k for k, item in ITEMS.items() if grade(item) == "pass"]
    thresholds = {}
    for d in (0, 1):
        for k in range(d, len(eligible) + 1):
            hypothetical = {key: "displaced" if i < d else "kept"
                            for i, key in enumerate(eligible[:k])}
            if evaluate(hypothetical)["beats_liquidation"]:
                thresholds[str(d)] = k
                break
    return {
        "scope": "PIP-277 synthetic resale run 1 | 2026-12-29 UTC | no measured returns",
        "currency": "USD", "days": SCHEDULE, "terms": TERMS,
        "file_sha256": {name: sha256((HERE / name).read_bytes()).hexdigest()
                        for name in ("Plan.md", "audit.py", "verify.py")},
        "items": {k: dict(item, grade=grade(item)) for k, item in ITEMS.items()},
        "all_liquidated_day_0": len(ITEMS) * TERMS["liquidation"],
        "min_kept_by_displacement_count_no_second_returns": thresholds,
        "extra_cost_to_reach_parity": ordinary["delta"],
        "cases": {
            "illustration": ordinary,
            "one_less_buyer": evaluate({k: v for k, v in BUYERS.items() if k != "01"}),
            "additional_displacement": evaluate(dict(BUYERS, **{"01": "displaced"})),
            "repeat_return": evaluate(dict(BUYERS, **{"01": "second_return"})),
            "no_buyers": evaluate({}),
            "slower_grading": evaluate(BUYERS, minutes=6),
        },
    }


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12)
    assert sys.flags.optimize == 0
    record = build()
    result = HERE / "Results.json"
    data = json.dumps(record, indent=2) + "\n"
    if not result.exists():
        with result.open("x", encoding="utf-8", newline="\n") as out:
            out.write(data)
    assert result.read_bytes() == data.encode("utf-8"), "Original retained. Investigate mismatch."
    for name, value in record["cases"].items():
        print(name, value["delta"], value["cumulative_direct_cash"])
