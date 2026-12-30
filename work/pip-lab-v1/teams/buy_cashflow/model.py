"""PIP-275. Offline conditional cash arithmetic, no marketplace or account connection."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from dataclasses import dataclass
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent
START, PRICE, CASH_COST, FLOOR, TARGET = map(D, (40000, 30000, 2000, 5000, 4000))
MONTHLY, TOP, FIXED, WAGE = map(D, (1200, 300, 345, 40))
HOURS, HANDOVER, PRICE_NEW, CAC = map(D, (10, 25, 60, 90))
VARIABLE, HOURS_NEW = D("0.15"), D("0.25")
ZERO = D(0)


def dollars(value):
    return float(value.quantize(D(".01"), rounding=ROUND_HALF_UP)) if isinstance(value, D) else value


def upper(value):
    return float(value.quantize(D(".01"), rounding=ROUND_CEILING))


@dataclass(frozen=True)
class Case:
    name: str
    start: D = MONTHLY
    retention: D = D(1)
    wage: D = WAGE
    variable: D = VARIABLE
    add: int = 0
    cac: D = CAC
    cash_only: bool = False


def cash_path(case: Case, months=16):
    """Book only funded months, reporting first blocked deficit and holding remaining cash."""
    opening = START if case.cash_only else START - PRICE - CASH_COST - HANDOVER * case.wage
    assert opening >= FLOOR
    retained = payout_cash = opening
    payouts = ZERO
    stopped = None
    rows = []
    for month in range(1, months + 1):
        acquired = case.add if month > 1 else 0
        added = case.add * (month - 1)
        gross = case.start * case.retention ** month + PRICE_NEW * added
        labor_hours = HOURS + HOURS_NEW * added
        variable, fixed, sales = gross * case.variable, FIXED, case.cac * acquired
        labor = case.wage * labor_hours
        net = gross - variable - fixed - labor - sales
        gap = ZERO
        if case.cash_only:
            status = "cash"
        elif stopped:
            status = "closed"
        elif retained + net < FLOOR:
            stopped = month
            gap = FLOOR - retained - net
            status = "unfunded"
        else:
            status = "active"
        if status != "active":
            gross = variable = fixed = sales = labor_hours = labor = net = ZERO
            acquired = added = 0
        retained += net
        payout_cash += net
        # In these paths no payout precedes a subsequent loss capable of touching the floor.
        assert retained >= FLOOR and payout_cash >= FLOOR
        paid = max(ZERO, min(TARGET, net, payout_cash - START))
        payout_cash -= paid
        payouts += paid
        assert abs(payout_cash + payouts - retained) < D("0.000001")
        rows.append(dict(case=case.name, month=month, status=status, opening=opening,
                         new_merchants=acquired, additional_active=added, receipts=gross,
                         variable=variable, fixed=fixed, sales_cost=sales, hours=labor_hours,
                         labor=labor, operating=net, cash=retained, surplus=retained-START,
                         unfunded_gap=gap, paid=paid, payout_cash=payout_cash,
                         paid_to_date=payouts))
    return rows


def first(rows, predicate):
    return next((r["month"] for r in rows if predicate(r)), None)


def summarize(rows):
    y = rows[:12]
    active = [r["operating"] for r in y if r["status"] == "active"]
    return dict(opening=rows[0]["opening"], operating12=sum(active, ZERO),
                cash12=y[-1]["cash"], cash16=rows[15]["cash"],
                cash60=rows[59]["cash"] if len(rows) >= 60 else None,
                paid12=y[-1]["paid_to_date"], paid16=rows[15]["paid_to_date"],
                active12=len(active), wins12=sum(v > 0 for v in active),
                losses12=sum(v < 0 for v in active), worst12=min(active, default=None),
                hit12=sum(v >= TARGET for v in active),
                first4k=first(rows, lambda r: r["operating"] >= TARGET),
                first_recovery=first(rows, lambda r: r["cash"] >= START and r["status"] == "active"),
                first_full_payment=first(rows, lambda r: r["paid"] == TARGET),
                first_unfunded=first(rows, lambda r: r["status"] == "unfunded"),
                short_at_stop=max(r["unfunded_gap"] for r in rows))


def hurdles():
    labor = WAGE * HOURS
    transition = CASH_COST + WAGE * HANDOVER
    sde = MONTHLY * (1-VARIABLE) - FIXED
    op = sde - labor
    need_running = TARGET + labor
    need_settled = need_running + (PRICE + transition) / 12
    month2_coefficient = CAC + WAGE*HOURS_NEW - PRICE_NEW*(1-VARIABLE)
    max_test = int((START-PRICE-transition+2*op-FLOOR) // month2_coefficient)
    # All larger additions are blocked in month 2. Include the first such example.
    tested = {n: cash_path(Case("inverse", add=n), 12) for n in range(max_test+2)}
    passes = [n for n, path in tested.items() if path[-1]["cash"] >= START+TARGET*12]
    assert passes and tested[max_test+1][1]["status"] == "unfunded"
    annual_contribution = (PRICE_NEW*(1-VARIABLE)-HOURS_NEW*WAGE)*66 - CAC*11
    assert 12*op + min(passes)*annual_contribution >= PRICE + transition + 12*TARGET
    return dict(sde=sde, operating=op, flat_payback_months=int((PRICE+transition)/op),
                min_sde_running=need_running, min_sde_settled=need_settled,
                max_annual_multiple_running=round(float(PRICE/(need_running*12)),6),
                max_annual_multiple_settled=round(float(PRICE/(need_settled*12)),6),
                min_receipts_running=upper((need_running+FIXED)/(1-VARIABLE)),
                min_receipts_settled=upper((need_settled+FIXED)/(1-VARIABLE)),
                max_price_break_even12=op*12-transition,
                max_price_to_earn48k12=op*12-transition-12*TARGET,
                annual_per_monthly_addition=annual_contribution,
                integer_additions_reaching_88k=passes,
                additions_above_this_blocked_month2=max_test)


def write_csv(filename, rows):
    with (ROOT/filename).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows({k:dollars(v) for k,v in row.items()} for row in rows)


def main():
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12")
    inv = hurdles()
    low, high = min(inv["integer_additions_reaching_88k"]), max(inv["integer_additions_reaching_88k"])
    cases = [Case("cash",cash_only=True), Case("flat"), Case("lost_top",start=MONTHLY-TOP),
             Case("decline",retention=D(".98")), Case("both",start=MONTHLY-TOP,retention=D(".98")),
             Case("higher_cost",wage=D(60),variable=D(".20")), Case("no_collections",start=ZERO),
             Case("unpaid_owner",wage=ZERO)]
    cases += [Case(f"add_{n}",add=n) for n in (2,10,20,low-1,low,high,high+1)]
    paths = {c.name:cash_path(c,16 if c.add else 60) for c in cases}
    result = {name:summarize(path) for name,path in paths.items()}
    assert result["cash"]["cash12"] == START and result["flat"]["cash12"] == D(10300)
    assert result["lost_top"]["operating12"] == D(240)
    assert result[f"add_{low-1}"]["cash12"] < START+12*TARGET
    assert result[f"add_{high+1}"]["first_unfunded"] == 3
    write_csv("Monthly.csv",[row for path in paths.values() for row in path])
    write_csv("Scenarios.csv",[dict(case=name,**s) for name,s in result.items()])
    summary = dict(study="PIP-275",as_of="2026-12-29 UTC",decision="STOP_PURCHASE",
                   basis="Hypothetical USD pre-tax, no debt or resale, hired equivalent labor except unpaid owner",
                   start=START,price=PRICE,transition=CASH_COST+HANDOVER*WAGE,floor=FLOOR,
                   verified_targets=0,real_transactions=0,illustrative_paths=len(paths),hurdles=inv,
                   scenarios={k:{m:v[m] for m in ("operating12","cash12","cash16","paid12","hit12","first_unfunded")}
                              for k,v in result.items()})
    (ROOT/"Summary.json").write_text(json.dumps(summary,indent=2,default=dollars)+"\n",encoding="utf-8")
    files = ("Plan.md","model.py","Monthly.csv","Scenarios.csv","Summary.json")
    receipt = {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in files}
    (ROOT/"Receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(inv,default=dollars))


if __name__ == "__main__":
    main()
