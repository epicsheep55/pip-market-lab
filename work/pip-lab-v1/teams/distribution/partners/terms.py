"""Run locally with Python 3.12. USD cents. No network or client records."""
from pathlib import Path
from hashlib import sha256
import csv
import json
import platform

HERE = Path(__file__).resolve().parent
ATTEMPTS, LIMIT, BASE_HOURS, DELIVERY = 20, 80, 14, 6
TIME_CENTS, SETUP, TARGET = 4000, 12, 400000
# Reference rates are dollars per hour. Percentages expressed in basis points.
# Buyer fees are on top. Seller deductions and friction reduce provider receipts.
SCENARIOS = (
    ("store_listing_favorable", 100, 350, 1000, 0),
    ("store_category_zero_provider_costs", 150, 350, 0, 0),
    ("store_category_favorable", 150, 350, 1000, 0),
    ("store_category_extra_friction", 150, 350, 1000, 200),
    ("codeable_if_open", 120, 1750, 0, 0),
)


def basis(amount, bp):
    result, fraction = divmod(amount * bp, 10000)
    assert fraction == 0
    return result


def calculate(name, rate, buyer, share, friction, wins):
    estimate = DELIVERY * rate * 100
    billed = estimate + basis(estimate, buyer)
    received = basis(basis(estimate, 10000 - share), 10000 - friction)
    hours = BASE_HOURS + DELIVERY * wins
    labor = TIME_CENTS * hours
    cash = received * wins
    m = cash - labor
    # Fixed cohorts. The one-month lag leaves one full cohort uncollected.
    year = 11 * cash - 12 * labor - SETUP * TIME_CENTS
    later = 4 * m
    return dict(case=name, wins=wins, hours=hours, rate_usd=rate, buyer_fee_bps=buyer,
                provider_fee_bps=share, friction_bps=friction, quote_cents=estimate,
                buyer_cents=billed, provider_cents=received, mature_cash_cents=cash,
                mature_surplus_cents=m, mature_one_unpaid_cents=m-received,
                y1_cash_cents=11*cash, y1_surplus_cents=year, y1_one_unpaid_cents=year-11*received,
                next4_surplus_cents=later, total16_surplus_cents=year+later,
                y1_no_lag_cents=year+cash)


def main():
    limit = min(ATTEMPTS, (LIMIT-BASE_HOURS)//DELIVERY)
    results, thresholds = [], {}
    for scenario in SCENARIOS:
        rows = [calculate(*scenario, wins) for wins in range(1, limit+1)]
        results.extend(rows)
        thresholds[scenario[0]] = {
            key: next((r["wins"] for r in rows if r[key] >= TARGET * months), None)
            for key, months in (("mature_surplus_cents", 1), ("y1_surplus_cents", 12),
                                ("total16_surplus_cents", 16), ("y1_no_lag_cents", 12))
        }
    with (HERE/"Terms.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    inputs = ["Plan.md", "TermsPlan.md", "terms.py", "Terms.csv", "../Protocol.md", "../Scoring.md"]
    receipt = dict(utc_day="2026-12-29", python=platform.python_version(),
                   description="Fewest hypothetical wins per 20 attempts. Null means none under 80 hours.",
                   access_assumed=True, confirmed_separate_qa_receipts=0,
                   cases=len(results), wins_by_target=thresholds,
                   sha256={p: sha256((HERE/p).read_bytes()).hexdigest() for p in inputs})
    (HERE/"Terms.json").write_text(json.dumps(receipt, indent=2)+"\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
