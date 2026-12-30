"""Reproduce PIP-263 illustrations, in whole USD except for rates. No live data."""
import json
from decimal import Decimal as D
from pathlib import Path
import sys


def amount(x):
    assert x == int(x)
    return int(x)


def scenarios():
    portfolio, stake, target = D(40000), D(4000), D(4000)
    idle = portfolio - stake
    tax = D("0.25")
    first = stake * D("1.20")
    swap_reserve = (first - stake) * tax
    next_sale = first * D("0.60")
    post_swap = idle - swap_reserve + next_sale
    fee = first * D("0.01")
    direct_reserve = (first - fee - stake) * tax
    direct_value = first - fee - direct_reserve
    coupon = stake * D("0.10")
    costs = stake * D("0.02")
    interest_reserve = (coupon - costs) * tax
    net_coupon = coupon - costs - interest_reserve
    rows = []
    for pct in (0, 5, 15):
        repaid = stake * (100 - pct) / 100
        gain = repaid + net_coupon - stake
        rows.append(dict(loss_pct=pct, principal_returned=amount(repaid),
                         annual_gain=amount(gain), portfolio_end=amount(portfolio+gain),
                         gain_available_without_consuming_principal=amount(max(gain, 0))))
    assert post_swap == 38680 and direct_value == 4564
    assert [r["annual_gain"] for r in rows] == [240, 40, -360]
    return {
        "task": "PIP-263", "as_of_utc": "2026-12-29",
        "classification": "Conditional USD illustrations only. Israeli tax residency assumed. No access or execution established.",
        "decision": "No substantiated recurring $4,000 monthly net income.",
        "single_portfolio": amount(portfolio), "one_alternative_slice": amount(stake),
        "other_cash": amount(idle), "monthly_goal": amount(target),
        "annual_goal": amount(12 * target), "reinvested_goal_end_year_1": amount(portfolio + 12 * target),
        "annual_required_gain_before_25pct_reserve_after_costs": amount(12 * target / (1 - tax)),
        "model_tax_pct": amount(100 * tax), "loss_credits_assumed": 0,
        "crypto_swap": dict(value=amount(first), taxable_gain_model=amount(first-stake),
                            tax_reserve=amount(swap_reserve), bank_receipts=0,
                            unreserved_cash=amount(idle-swap_reserve),
                            year_2_sale=amount(next_sale), year_2_loss=amount(next_sale-first),
                            ending_total=amount(post_swap), net_change=amount(post_swap-portfolio)),
        "crypto_direct_sale_instead": dict(gross=amount(first), exit_cost=amount(fee),
                        tax_reserve=amount(direct_reserve), conditional_net_proceeds=amount(direct_value),
                        gain=amount(direct_value-stake), ending_total=amount(idle+direct_value),
                        gain_if_cost_nondeductible=amount(first-fee-swap_reserve-stake)),
        "fx_separate_pretax": dict(usd_return_pct=20, ils_per_usd_change_pct=-10,
                            ils_return_pct=amount((first/stake * D("0.90")-1)*100)),
        "loan": dict(annual_gross=amount(coupon), cost=amount(costs), tax_reserve=amount(interest_reserve),
                     net_coupon=amount(net_coupon), monthly_equivalent_only=amount(net_coupon/12),
                     net_coupon_if_cost_nondeductible=amount(coupon-costs-coupon*tax),
                     first_11_month_receipts=0, outcomes=rows),
        "evidence": "README.md", "independent_check": "independent/Review.md",
        "unresolved": ["access and tax classification", "actual bank settlement", "exact costs and exits", "repeatability"],
        "live_trades": 0, "simulated_trades": 0
    }


if __name__ == "__main__":
    output = Path(__file__).with_name("Summary.json")
    data = json.dumps(scenarios(), indent=2, ensure_ascii=False) + "\n"
    if sys.argv[1:] == ["--check"]:
        assert output.read_text(encoding="utf-8") == data
        print("Reproduced PIP-263 summary.")
    else:
        output.write_text(data, encoding="utf-8", newline="\n")
