"""Check published aggregate counts only. Python 3.12, standard library."""
from fractions import Fraction
from math import exp, sqrt
from pathlib import Path
import json
import sys


def null_lower_tail(n, k):
    """P(X <= k) under Binomial(n, 4/5), evaluated with integers."""
    term = total = 1
    for j in range(1, k + 1):
        term = term * 4 * (n - j + 1) // j
        total += term
    return total / (5 ** n)


assert sys.version_info[:2] == (3, 12)
# Gallino & Moreno, 2018, Tables 3 and 4. Treatment first.
orders_all = (349688, 86294)
orders = (169025, 42091)
flag = (4361, 1135)
assert (sum(orders_all), sum(orders), sum(flag)) == (435982, 211116, 5496)
ot, oc = orders
rt, rc = flag
scale = Fraction(1000, oc)
order_delta = scale * (Fraction(ot, 4) - oc)
flag_delta = scale * (rc - Fraction(rt, 4))
unflagged_delta = scale * (Fraction(ot - rt, 4) - (oc - rc))
assert order_delta + flag_delta == unflagged_delta
treated_rate, control_rate = Fraction(rt, ot), Fraction(rc, oc)
assert round(float(treated_rate * 100), 2) == 2.58
assert round(float(control_rate * 100), 2) == 2.70
# This is a sensitivity bound on the observed counts if full refunds require returns.
lo = -scale * Fraction(rt, 4)
hi = scale * rc
assert lo < flag_delta < hi < 73
# Column 4, Table 7. Approximate odds interval calculated from rounded values.
b, se = -0.047, 0.019
# Table 4, Study 2.
ut, uc = 1218498, 1171157
ct, cc = 78159, 68326
assert ut + uc == 2389655 and ct + cc == 146485
assert round(100 * ct / ut, 2) == 6.41 and round(100 * cc / uc, 2) == 5.83
out = {
    "article": "https://doi.org/10.1287/msom.2017.0686",
    "study_1": {
        "excluded_later_orders": sum(orders_all) - sum(orders),
        "share_mature": sum(orders) / sum(orders_all),
        "treatment_any_return_share": float(treated_rate),
        "control_any_return_share": float(control_rate),
        "fewer_any_return_per_1000_placed": float(1000 * (control_rate - treated_rate)),
        "intended_4_to_1_per_1000_control_orders": {
            "additional_orders": float(order_delta),
            "fewer_with_any_return": float(flag_delta),
            "additional_without_any_return": float(unflagged_delta),
            "possible_fewer_full_refunds_if_return_required": [float(lo), float(hi)],
        },
        "one_sided_flag_p_if_independent_single_order_sessions": null_lower_tail(sum(flag), rt),
        "weighted_odds_ratio": exp(b),
        "weighted_odds_ratio_wald_95": [exp(b - 1.96 * se), exp(b + 1.96 * se)],
        "all_days_intended_split_additional_orders_per_1000": 1000 * (orders_all[0] / (4 * orders_all[1]) - 1),
    },
    "study_2": {
        "observed_treatment_share": ut / (ut + uc),
        "nominal_equal_allocation_imbalance_in_se_if_independent": (ut - uc) / sqrt(ut + uc),
        "conversion_difference_percentage_points": 100 * (ct / ut - cc / uc),
        "share_of_assigned_treated_who_engaged": 69593 / ut,
        "multiple_sizes_share_treatment": 85 / 14142,
        "multiple_sizes_share_control": 100 / 12095,
        "orders_difference_table_4_vs_6": 201757 - 196330,
    },
    "screen_required_share_of_full_refunds": 73 / 120,
}
receipt = Path(__file__).with_name("Arithmetic.json")
if sys.argv[1:] == ["--record"]:
    with receipt.open("x", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
        f.write("\n")
else:
    assert len(sys.argv) == 1
    assert json.loads(receipt.read_text(encoding="utf-8")) == out
    print("Aggregate totals, rates, sensitivity bounds and receipt match.")
