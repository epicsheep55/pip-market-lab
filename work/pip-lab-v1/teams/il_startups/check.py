"""Reproduce PIP-264 cash requirements. No portfolio returns or external data fetches."""
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import sys

BASE = Path(__file__).resolve().parent
ACCOUNT, MONTH, MONTHS = 40_000, 4_000, 12
GOAL = ACCOUNT + MONTH * MONTHS


def percent(amount, balance):
    return float((Decimal(amount * 100) / balance).quantize(Decimal("0.0001")))


def cash_test(lock):
    liquid = ACCOUNT - lock
    needed_without_exit = GOAL - liquid
    needed_at_par = GOAL - liquid - lock
    assert liquid + needed_without_exit == GOAL
    assert liquid + needed_at_par + lock == GOAL
    return dict(committed_usd=lock, liquid_usd=liquid,
                month_1_pct=percent(MONTH, liquid),
                year_no_cash_pct=percent(needed_without_exit, liquid),
                year_par_return_pct=percent(needed_at_par, liquid))


def common_payout(net_equity):
    # Invented one preferred class, 1x non-participating. The 1% holder
    # owns 1% of the common pool after issuing a 20% preferred interest.
    protected = min(net_equity, 2_000_000)
    converted = net_equity // 5
    paid_first = max(protected, converted)
    common = net_equity - paid_first
    assert common >= 0
    return common // 100


def result():
    scenarios = [cash_test(x) for x in [0, 4_000, 10_000]]
    assert scenarios[1]["year_no_cash_pct"] == 144.4444
    assert scenarios[2]["year_par_return_pct"] == 160
    assert [common_payout(x) for x in [1_500_000, 5_000_000, 20_000_000]] == [0, 30_000, 160_000]
    assert (35_000_000 - 1_380_000 - 2_560_000) == 31_060_000
    return {
        "task": "PIP-264", "review_date_utc": "2026-12-29",
        "lead": "il_startups", "independent": "independent/Review.md",
        "result": "Research only. Startup proceeds do not establish recurring monthly cash.",
        "baseline_2026_coordinator_caps_ils": {"per_investment": 11900, "rolling_12_months": 23800},
        "private_offer_nonexempt_offerees_rolling_12_months": 35,
        "owner_qualified": None, "current_registration_verified": False,
        "current_investor_costs_usd": None, "realized_investor_returns_verified": False,
        "trades": 0, "payouts_verified": 0, "eligible_for_live_use": False,
        "hypothetical_usd": {"one_account": ACCOUNT, "monthly_goal": MONTH,
                             "settled_cash_target_month_12": GOAL, "interim_startup_cash": 0},
        "required_net_gains_pct_of_opening_liquid_capital": scenarios,
        "scope_sha256": hashlib.sha256((BASE / "Scope.md").read_bytes()).hexdigest(),
        "calculation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    }


if __name__ == "__main__":
    report = result()
    file = BASE / "Summary.json"
    if sys.argv[1:] == ["--write"]:
        file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    assert json.loads(file.read_text(encoding="utf-8")) == report
    print("Verified 3 cash requirements, 3 preference outcomes, 1 issuer cost example and summary.")
