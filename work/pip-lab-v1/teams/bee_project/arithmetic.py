"""Our own hand-checkable examples. No project imports, network, AI model or market data."""
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
from math import comb
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent


def decimal(x, places=8):
    return f"{Decimal(x.numerator) / Decimal(x.denominator):.{places}f}"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def prob_at_least(total, wins, selected, hits):
    """All subgroups of a fixed size are equally likely under this null hypothesis."""
    return sum((F(comb(wins, k) * comb(total - wins, selected - k), comb(total, selected))
                for k in range(hits, min(wins, selected) + 1)), F(0))


def cutoff_example():
    # Same 52 scores and same first 48 labels. Only the four future outcomes change.
    # One 52-observation window is enough. At cutoff zero all 52 are selected.
    # Ties favor the first (lowest) candidate in the public threshold search.
    rows = []
    for future_wins in (0, 4):
        K = 12 + future_wins
        all_rows = prob_at_least(52, K, 52, K)
        four_high = prob_at_least(52, K, 4, future_wins)
        require(all_rows == 1, "all draws")
        chosen = 100 if four_high < F(1, 20) else 0
        rows.append(dict(wins_in_final_four=future_wins, cutoff_0_p=decimal(all_rows),
                         cutoff_100_p=decimal(four_high), chosen_cutoff=chosen,
                         eligible_first_48=0 if chosen else 48))
    require(rows[0]["eligible_first_48"] == 48 and rows[1]["eligible_first_48"] == 0, "label effect")
    return rows


def counterexamples():
    cost = F(624, 100000)
    change = F(1, 1000)
    weekly = 4 * change - cost
    require(weekly == F(-224, 100000), "a positive price change may lose after cost")
    # Valid two-bar call: the gain crosses 4.1% first. The loss barrier crosses next.
    bars = [[100, 105, 99, 102], [102, 103, 78, 90]]
    loss, gain = F(21, 100), F(41, 1000)
    first, second = bars
    require(first[1] > 100 * (1 + gain) and first[2] > 100 * (1 - loss) > second[2], "crossing order")
    stop_first = (-loss * 4 / 2) - cost
    first_cross = (gain * 4 / 2) - cost
    require(stop_first < 0 < first_cross, "opposite signs")
    # Missing numeric signals may update the internal growth factor and then disappear.
    missing = float("nan")
    require(not (missing < 50) and not (missing >= 50), "floating point missing data")
    hidden = F(11, 10) * F(11, 10)
    visible = F(11, 10)
    weight = [F(9, 10)**i for i in range(10)]
    head = sum(weight[:6]) / sum(weight)
    tail = sum(weight[-6:]) / sum(weight)
    require(head > tail and len(set(["A"]*6)) == 1, "order and duplication")
    original = F(2, 4) * 100
    after = F(2, 10) * 100
    require(original >= 40 > after, "fixed threshold drift")
    threshold = {}
    for scenario, fixed, bps in (("standard", 3100, 20), ("stress", 6200, 50)):
        r = (1 + F(2 * fixed, 620000)) / (1 - F(bps, 10000))**2 - 1
        threshold[scenario] = decimal(r * 100)
    return {
        "scope": "Hypothetical arithmetic only. No app, market data, order or return reproduction.",
        "source_lines": {
            "rescaling_and_cutoff": "overview.py 200-229, functions.py 328-400",
            "weighting": "functions.py 74-128",
            "missing_numeric_signals": "functions.py 951-957, 1006-1009, 1039",
            "direction_and_cost": "functions.py 970-1008, overview.py 387-405",
        },
        "one_window": {"observations": 52, "first_48_scores": 0, "first_48_wins": 12,
                       "last_four_scores": 100, "two_possible_endings": cutoff_example()},
        "fixed_threshold_40_score_for_raw_2": {"range_0_to_4": int(original), "range_0_to_10": int(after)},
        "six_positive_slots": {"simple": 6, "distinct_sources_if_all_same": 1,
                               "first_six_weighted": decimal(head), "last_six_weighted": decimal(tail)},
        "one_week_move_0_1pct_leverage_4_cost_0_624pct_net_pct": decimal(weekly * 100),
        "two_week_call": {"ohlc": bars, "stop_pct": "21", "target_pct": "4.1",
                          "leverage": 4, "cost_pct": "0.624",
                          "full_horizon_stop_priority_pct": decimal(stop_first * 100),
                          "first_crossing_same_scaling_pct": decimal(first_cross * 100)},
        "numeric_nan_followed_by_eligible_two_10pct_gains_no_charges": {
            "second_level_if_missing_first_row_affects_growth": decimal(hidden),
            "level_if_only_visible_qualifier_counted": decimal(visible)},
        "pip_62c_ticket_break_even_pct_before_rounding": threshold,
    }


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--record"]), "mode")
    content = dict(script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                   source_receipt_sha256=sha256((HERE / "Sources.json").read_bytes()).hexdigest(),
                   examples=counterexamples())
    payload = (json.dumps(content, sort_keys=True, indent=2) + "\n").encode("ascii")
    dst = HERE / "Arithmetic.json"
    if sys.argv[1:]:
        with dst.open("xb") as handle:
            handle.write(payload)
    require(dst.read_bytes() == payload, "receipt mismatch")
    print("PASS", sha256(payload).hexdigest())
