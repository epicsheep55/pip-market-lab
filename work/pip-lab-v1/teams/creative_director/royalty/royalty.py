"""Standalone counterfactual ledgers. Python 3.12, pure standard library, local files only."""
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
from hashlib import sha256
import json
import csv
import sys

ROOT = Path(__file__).resolve().parent
BUDGET, GOAL, HOURLY = D(40000), D(4000), D(40)
PHOTO, ICE = D(37500), D(39600)
PHOTO_LTM, LUMP, ICE_LTM = D(9719), D(8000), D(4642)
def cents(n):
    return D(n).quantize(D("0.01"), rounding=ROUND_HALF_UP)

def usd(n):
    return float(cents(n))

def monthstr(y, m, offset):
    i = m - 1 + offset
    return f"{y+i//12:04d}-{i%12+1:02d}"

def run(asset, label, friction="0.02", scale="1", delay=0, decay="1", remove=False, remove_license=False, free=False):
    photo = asset == "photo"
    price = PHOTO if photo else ICE
    annual = (PHOTO_LTM - (LUMP if remove_license else 0)) if photo else ICE_LTM
    fee = D(99) if photo and not free else D(0)
    # Counterfactual waiver only for trademark. No evidence of a 2016 purchase fee.
    first, n, end = (2,5,16) if photo else (1,35,104+delay)
    start_date = (2016,12) if photo else (2022,2)
    events = {}
    for k in range(n):
        due = (104 if not photo and k == 34 else first + 3*k) + delay
        factor = D("0.4") if not photo and k == 34 else D(1)
        events[due] = annual / 4 * factor * D(scale) * D(decay)**(k//4)
    if remove:
        # Remove the earliest tied maximum without dropping collection effort.
        events[max(events, key=events.get)] = D(0)
    cash = BUDGET - price
    hours = D(4)
    raw_sum = gross_sum = net_sum = fee_sum = D(0)
    rows, checkpoints = [], {}
    for m in range(1, end+1):
        raw_sum += events.get(m, D(0))
        gross = cents(raw_sum) - gross_sum
        admin = fee if (m-1)%12 == 0 else D(0)
        after = cents(raw_sum * (1 - D(friction))) - net_sum
        hours += D("0.5") if m in events else D(0)
        cash += after - admin
        gross_sum += gross
        net_sum += after
        fee_sum += admin
        assert cash == BUDGET - price + net_sum - fee_sum
        rows.append(dict(asset=asset, scenario=label, m=m, period=monthstr(*start_date,m-1),
                     modeled_receipt_before_charges=usd(gross), admin=usd(admin),
                     modeled_friction=usd(gross-after), net_flow=usd(after-admin), cash=usd(cash),
                     owner_hours_to_date=usd(hours)))
        if m in {12,16,end}:
            prior = D(str(checkpoints["12"]["net_receipts"])) if m == 16 else D(0)
            finished = not photo and m == end
            checkpoints[str(m)] = dict(
                receipts_before_charges=usd(gross_sum), friction=usd(gross_sum-net_sum),
                administration=usd(fee_sum), net_receipts=usd(net_sum-fee_sum),
                months_13_16_net_receipts=usd(net_sum-fee_sum-prior) if m == 16 else None,
                cash_excluding_unpriced_rights=usd(cash), no_exit_proceeds_net_vs_cash=usd(cash-BUDGET),
                actual_exit_value=None, expiry_value_assumed=0 if finished else None,
                owner_hours=usd(hours), time_reserve=usd(HOURLY*hours),
                receipts_less_time_reserve=usd(net_sum-fee_sum-HOURLY*hours),
                no_exit_proceeds_net_vs_cash_less_time=usd(cash-BUDGET-HOURLY*hours),
                months_net_flow_at_least_goal=sum(r["net_flow"] >= GOAL for r in rows),
                months_zero_receipts=sum(r["modeled_receipt_before_charges"] == 0 for r in rows),
                negative_cashflow_months=sum(r["net_flow"] < 0 for r in rows),
                worst_monthly_flow=min(r["net_flow"] for r in rows),
                required_net_exit_for_goal=usd(BUDGET+GOAL*m-cash) if m in (12,16) else None,
                net_profit_with_recovery_at_cost_if_sale=usd(cash+price-BUDGET) if not finished else None,
                capital_loss_if_half_cost_exit=usd(cash+price/2-BUDGET) if not finished else None)
    return rows, dict(asset=asset, label=label, acquisition=usd(price), payout_friction=friction,
        receipt_scale=scale, delay_months=delay, annual_retention=decay, omit_largest_payment=remove,
        omit_major_license=remove_license, annual_fee=usd(fee), terminal_month=end,
        checkpoints=checkpoints)

def build():
    assert sys.version_info[:2] == (3,12), "Use Python 3.12"
    cases = {}
    ledger = []
    for asset in ("photo","trademark_waiver"):
        settings = dict(no_charges=dict(friction="0",free=True),base={},lag=dict(delay=3),
            half=dict(scale="0.50"),annual_decay=dict(decay="0.75"),higher_cost=dict(friction="0.05"),
            missing_largest=dict(remove=True),
            combined=dict(delay=3,scale="0.50",decay="0.75",friction="0.05",remove=True))
        if asset == "photo":
            settings["without_license"] = dict(remove_license=True)
        for label, kwargs in settings.items():
            rows, summary = run(asset, label, **kwargs)
            ledger.extend(rows)
            cases[asset+"/"+label] = summary
    with (ROOT/"Monthly.csv").open("w",newline="",encoding="utf-8") as out:
        writer = csv.DictWriter(out,fieldnames=ledger[0].keys())
        writer.writeheader()
        writer.writerows(ledger)
    standard = ICE+max(ICE*D("0.01"),D(500))
    favorable = BUDGET-PHOTO + 2*PHOTO + PHOTO_LTM
    result = dict(scope="PIP-269 | historical auction terms and hypothetical timing | USD",
        as_of_utc="2026-12-29", decision="REJECT_BOTH_FOR_INCOME", actual_trades=0,
        actual_payments_verified=0, eligibility_verified=False, tax_fx_unresolved=True,
        benchmark=dict(capital=40000, month_12=88000, month_16=104000, monthly_net=4000),
        pilot_8_affordable=False, current_availability_verified=False, monthly_rows=len(ledger),
        photo=dict(purchase=37500, prior_year_share=9719, concentrated_license=8000,
                   one_license_percent=usd(100*LUMP/PHOTO_LTM), annual_after_deletion=1719,
                   full_repeat_with_immediate_year_end_double_purchase_price_no_fees=usd(favorable),
                   shortfall_even_with_buyback=usd(BUDGET+12*GOAL-favorable),
                   approximate_annual_pre_fee_receipts_if_resold_at_cost=usd((12*GOAL+99)/D("0.98")),
                   target_multiplier_of_reported_annual_if_resold_at_cost=usd((12*GOAL+99)/D("0.98")/PHOTO_LTM)),
        trademark=dict(purchase=39600, annual=4642, expiry="2030-08-17", advertised_years=8.60,
                       standard_cost=usd(standard), standard_excess=usd(standard-BUDGET),
                       waiver_proven=False, flat_break_even_max_friction_pct=usd((1-ICE/(ICE_LTM*D("8.60")))*100)),
        scenarios=cases,
        sha256={f:sha256((ROOT/f).read_bytes()).hexdigest() for f in
                     ["Plan.md","TermsAddendum.md","Sources.md","royalty.py","Monthly.csv"]})
    assert sum(r["net_flow"]>=GOAL for r in ledger) == 0
    assert standard == 40100 and favorable == 87219
    assert cases["photo/without_license"]["checkpoints"]["12"]["net_receipts"] == 1585.62
    assert cases["photo/base"]["checkpoints"]["12"]["net_receipts"] == 9425.62
    assert cases["trademark_waiver/base"]["checkpoints"]["104"]["no_exit_proceeds_net_vs_cash"] == -477.22
    (ROOT/"Summary.json").write_text(json.dumps(result, indent=2,ensure_ascii=False)+"\n", encoding="utf-8")
    for k, v in cases.items():
        print(k, [tuple(s[z] for z in ["net_receipts","cash_excluding_unpriced_rights","no_exit_proceeds_net_vs_cash_less_time"]) for s in v["checkpoints"].values()])
    print(len(ledger),"monthly records.")
if __name__ == "__main__":
    build()
