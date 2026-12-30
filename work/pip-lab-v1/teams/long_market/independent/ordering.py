"""Post-result order sensitivity. Synthetic reversals are not historical cohorts."""
from rebuild import HERE, read_checked, prices, grow, spend, reverse_limits, forced, EPS, T, file_hash
from math import prod
from decimal import Decimal
import json


def record(start, years, seed, returns):
    switch = start + years
    result = grow(seed, [returns[y] for y in range(start, switch)])
    opening = result["growth_end"]
    rows = {}
    for label, sequence in [("chronological", list(range(switch, switch + 20))),
                            ("reversed", list(range(switch + 19, switch - 1, -1)))]:
        factors = [returns[y] for y in sequence]
        terminal = prod(factors) * opening
        outcome = spend(opening, factors)
        required = reverse_limits(opening, factors)["required_capital"]
        assert outcome["capital_kept"] == forced(opening, factors, T)[1]
        if label == "chronological":
            reference = terminal
        else:
            assert abs(reference - terminal) < EPS
        rows[label] = {"full_years": outcome["full"], "partial_years": outcome["partial"],
                       "retained": bool(outcome["capital_kept"]), "earned_years": outcome["spend_earned"],
                       "closed": round(float(outcome["end"]), 2), "paid": round(float(outcome["paid"]), 2),
                       "required": round(float(required), 2) if required is not None else None}
    return {"start": start, "first_payment_year": switch, "draw_start": round(float(opening), 2),
            "no_draw_final": round(float(reference), 2), **rows}


def audit():
    locked = json.loads((HERE / "Lock.json").read_text())["input_hashes"]
    assert all(file_hash(HERE / key) == digest for key, digest in locked.items())
    frozen_hash = file_hash(HERE / "Frozen.json")
    assert frozen_hash == "0d09c0b8807334f0064c0b827bba2dc7bcd74a789511603ea364bb73373a54c2"
    observations, _ = read_checked()
    seed, returns = prices("Equity", 0, observations)
    result = {"status": "Exploratory after independent results were frozen. Historical Equity Base vs synthetic order.",
              "frozen_sha256": frozen_hash, "script_sha256": file_hash(HERE / "ordering.py")}
    for years in (40, 50):
        sample = [record(y, years, seed, returns) for y in range(1928, 2005 - years)]
        actual = {row["start"] for row in sample if row["chronological"]["retained"]}
        reverse = {row["start"] for row in sample if row["reversed"]["retained"]}
        largest_failure = max((r for r in sample if not r["chronological"]["retained"]),
                              key=lambda r: r["draw_start"])
        smallest_pass = min((r for r in sample if r["chronological"]["retained"]), key=lambda r:r["draw_start"])
        result[str(years)] = {"starts": len(sample), "shared_calendar": [sample[-1]["start"], 1928 + years + 19],
                              "actual_kept": len(actual), "reversed_kept": len(reverse),
                              "both": sorted(actual & reverse), "actual_only": sorted(actual - reverse),
                              "reversed_only": sorted(reverse - actual), "largest_start_failing": largest_failure,
                              "smallest_start_passing": smallest_pass, "earliest": sample[0]}
    return result


if __name__ == "__main__":
    receipt = HERE / "OrderSensitivity.json"
    result = audit()
    if receipt.exists():
        assert json.loads(receipt.read_text()) == result
    else:
        receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(json.dumps(result, indent=2))
