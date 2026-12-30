"""Compare the sealed independent reference against the operator's JSON."""
from copy import deepcopy
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent.parent / "opportunities"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique_object(items):
    as_dict = dict(items)
    assert len(items) == len(as_dict)
    return as_dict


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_float=D, object_pairs_hook=unique_object)


def dollars(value):
    return format(value, ".2f")


def rate(value):
    return format(D(value), ".6f")


def expected_allocations(ref):
    for item in ref["choices"]:
        yield dict(
            capital=item["reserve_usd"] + item["locked_usd"] + item["public_usd"],
            reserve_pct=item["reserve_pct"],
            private_pct=item["locked_pct"],
            protected=dollars(item["reserve_usd"]),
            illiquid=dollars(item["locked_usd"]),
            liquid_strategy=dollars(item["public_usd"]),
            gain_target=dollars(item["gain_at_cost_usd"]),
            need_at_cost_pct=rate(item["at_cost_pct"]),
            need_if_lost_pct=rate(item["loss_pct"]),
            need_for_liquid_end_pct=rate(item["cash_pct"]),
            accessible_if_at_cost_target_met=dollars(item["available_at_cost_threshold_usd"]),
        )


def expected_growth(ref):
    for item in ref["growth"]:
        yield dict(
            capital=item["opening_usd"],
            gain_hurdle_pct=rate(item["annual_pct"]),
            monthly_with_draws_pct=rate(item["payout_monthly_pct"]),
            effective_annual_with_draws_pct=rate(item["payout_effective_annual_pct"]),
            months=12,
            distributions=item["total_draws_at_payout_rate_usd"],
        )


def compare_rows(lead, expected, keys):
    observed = set()
    count = 0
    assert len(lead) == len(expected)
    for row in lead:
        key = tuple(row[k] for k in keys)
        assert key not in observed, ("duplicate", key)
        observed.add(key)
        matches = [x for x in expected if tuple(x[k] for k in keys) == key]
        assert len(matches) == 1
        assert set(row) == set(matches[0])
        for field, value in matches[0].items():
            assert type(row[field]) is type(value) and row[field] == value, (key, field, value, row[field])
            count += 1
    return count


def compare(ref, primary):
    assert primary["experiment"] == "PIP-267"
    assert primary["assumptions"] is True and primary["executable"] is False
    assert primary["plan"] == sha(STUDY / "Plan.md")
    assert primary["logic"] == sha(STUDY / "budget.py")
    return {
        "choice_fields": compare_rows(primary["allocations"], list(expected_allocations(ref)), ("reserve_pct", "private_pct")),
        "growth_fields": compare_rows(primary["growing"], list(expected_growth(ref)), ("capital",)),
    }


def test_mismatches(ref, primary):
    trials = []
    for group, key, value in (
        ("allocations", "liquid_strategy", "40000.01"),
        ("allocations", "need_if_lost_pct", "120.000001"),
        ("growing", "months", 13),
        ("growing", "capital", 80_000),
    ):
        changed = deepcopy(primary)
        changed[group][0][key] = value
        try:
            compare(ref, changed)
        except AssertionError:
            trials.append(f"{group}.{key}")
        else:
            raise RuntimeError("incorrect substitution passed")
    return trials


def main():
    assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
    freeze = load(HERE / "Freeze.json")
    assert freeze["output"]["Reference.json"] == sha(HERE / "Reference.json")
    assert freeze["inputs"]["reconstruct.py"] == sha(HERE / "reconstruct.py")
    assert freeze["inputs"]["../../opportunities/Plan.md"] == sha(STUDY / "Plan.md")
    ref = load(HERE / "Reference.json")
    primary = load(STUDY / "Hurdles.json")
    counts = compare(ref, primary)
    record = {
        "study": "PIP-267",
        "matched": counts,
        "mismatches": 0,
        "rejected_mutations": test_mismatches(ref, primary),
        "sha256": {str(k): sha(HERE / k) for k in (
            "compare.py", "Freeze.json", "Reference.json", "../../opportunities/Plan.md",
            "../../opportunities/budget.py", "../../opportunities/Hurdles.json"
        )},
        "interpretation": "The annual equivalent of a rate that funds withdrawals assumes compounding for comparison. Actual payouts remove those dollars.",
    }
    content = (json.dumps(record, indent=2) + "\n").encode("utf-8")
    receipt = HERE / "Comparison.json"
    if sys.argv[1:] == ["--seal"]:
        with receipt.open("xb") as handle:
            handle.write(content)
    else:
        assert not sys.argv[1:]
    assert receipt.read_bytes() == content
    print(content.decode())


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    main()
