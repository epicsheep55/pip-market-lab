"""Offline planning hypotheses. USD, fractional expected volume and monthly collections."""
from decimal import Decimal as D
from pathlib import Path
import json
import math

HERE = Path(__file__).resolve().parent
unit = json.loads((HERE / "Model.json").read_text(encoding="utf-8"), parse_float=D, parse_int=D)
labor = D(40)
goal = D(4000)


def money(x):
    return float(round(x, 2))


def model(name, inflow, churn_multiplier=1, service_multiplier=1):
    active = D(0)
    price = unit["price"]
    net_price = price * (1 - unit["fee_rate"])
    service = service_multiplier * unit["fulfillment_hours"]
    churn = unit["churn_rate"] * churn_multiplier
    assert unit["lag_months"] == 1
    prior_billed = D(0)
    total_cash = D(0)
    total_economic = D(0)
    receipts = []
    for m in range(1, 25):
        retained = active * (1 - churn)
        starts = min(D(inflow), unit["cap_active"] - retained)
        active = retained + starts
        billed = active * price
        # Failed outreach must consume time even in the dry case.
        effort = starts if inflow else unit["new_per_month"]
        hours = active * service + unit["fixed_hours"] + effort * unit["cac_hours"]
        spending = active * unit["variable_cash"] + unit["fixed_cash"] + effort * unit["cac_cash"]
        if m == 1:
            hours += unit["setup_hours"]
            spending += unit["setup_cash"]
        proceeds = prior_billed * (1 - unit["fee_rate"])
        cash = proceeds - spending
        economic = cash - hours * labor
        total_cash += cash
        total_economic += economic
        receipts.append(dict(month=m, active=active, starts=starts, hours=hours, invoiced=billed,
                             collected_after_fees=proceeds, spending=spending, cash=cash,
                             economic=economic, cash_balance=total_cash,
                             economic_balance=total_economic))
        prior_billed = billed

    def summary(rows):
        totals = {field:money(sum(r[field] for r in rows)) for field in
                  ("starts", "hours", "invoiced", "collected_after_fees", "spending", "cash", "economic")}
        return dict(**totals, average_economic=money(sum(r["economic"] for r in rows) / len(rows)),
                    target_months=sum(r["economic"] >= goal for r in rows),
                    months_below_zero=sum(r["economic"] < 0 for r in rows),
                    worst_month=money(min(r["economic"] for r in rows)))

    # Level membership, including costs of replacing lapses at the rate specified.
    variable = unit["variable_cash"] + labor * service
    replacement = unit["cac_cash"] + labor * unit["cac_hours"]
    overhead = unit["fixed_cash"] + labor * unit["fixed_hours"]
    margin = net_price - variable - replacement * churn
    reachable = min(unit["cap_active"], inflow / churn)
    threshold = math.ceil((goal + overhead) / margin)
    steady = reachable * margin - overhead
    if not inflow:
        steady -= unit["new_per_month"] * replacement
    assert threshold * margin - overhead >= goal > (threshold - 1) * margin - overhead
    assert abs((total_cash - total_economic) - labor * sum(r["hours"] for r in receipts)) < D(".0001")
    return dict(name=name, steady_margin=money(margin), required_active=threshold,
                modeled_long_run_active=money(reachable), steady_economic=money(steady),
                min_cash=money(min(r["cash_balance"] for r in receipts)),
                min_economic=money(min(r["economic_balance"] for r in receipts)),
                first_target_month=next((r["month"] for r in receipts if r["economic"] >= goal), None),
                year_1=summary(receipts[:12]),year_2=summary(receipts[12:]),
                monthly=[{k: money(v) if k != "month" else v for k,v in r.items()} for r in receipts])


if __name__ == "__main__":
    cases = [model("Base", 2), model("Half starts", 1), model("Combined downside", 1, 2, 2),
             model("No buyers, same prospecting", 0)]
    (HERE / "Economics.json").write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    for case in cases:
        print({k:v for k,v in case.items() if k != "monthly"})
