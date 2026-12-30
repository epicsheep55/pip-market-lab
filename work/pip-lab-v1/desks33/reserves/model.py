"""Illustrations only, integer cents. No bank or order code. No real entitlement."""
from __future__ import annotations

from collections import Counter
import json

UNIT = 10000
FEE = 200
RATE_PER_MILLE = 3
TARGET = 400000


def placeable(budget, months, fee, rate):
    """Flat upfront fee and a strict positive coupon test on this whole deposit."""
    if any(type(x) is not int or x < 0 for x in (budget,months,fee,rate)) or not months:
        raise ValueError("integer cents and positive tenor required")
    lots = max(0,(budget-fee)//UNIT)
    principal = lots * UNIT
    return principal if principal*months*rate//1000 > fee else 0


def simulate(dollars, percent, mode="compound", shock="base"):
    if (type(dollars) is not int or dollars <= 0 or type(percent) is not int
            or percent not in (80,100) or mode not in ("compound","control","payout")
            or shock not in ("base","fee","zero","delay","loss")):
        raise ValueError("invalid scenario")
    initial = dollars * 100
    core = dollars * percent
    liquid = dollars * 10
    growth = initial - core
    cash = core
    fee = FEE if shock != "fee" else 10000
    delay = int(shock == "delay")
    failure = False
    contracts = []
    rows = []
    for month in range(13):
        income = loss = fees = placed = paid = principal_received = 0
        # Contracts are debited on entry and credited only on the scheduled settlement day.
        due = [x for x in contracts if x["settles"] == month]
        contracts = [x for x in contracts if x["settles"] != month]
        for instrument in due:
            face = instrument["face"]
            missing = face * 5 // 100 if shock == "loss" and month == 1 else 0
            failure |= missing > 0
            loss += missing
            principal_received += face-missing
            income += instrument["interest"]
        cash += principal_received+income
        previously_locked = sum(x["face"] for x in contracts)
        available = cash-liquid
        rate = 0 if shock=="zero" and month>3 else RATE_PER_MILLE
        commits = []
        if month==0:
            commits = [(term, placeable(available//3, term, fee, rate)) for term in (1,2,3)]
            if not all(principal for term,principal in commits):
                commits = []
        elif due and month+3<=12 and not failure:
            limit = available if mode=="compound" else min(available,principal_received+fee)
            allowed = placeable(limit,3,fee,rate)
            if allowed:
                commits.append((3,allowed))
        for term, amount in commits:
            cash -= amount+fee
            fees += fee
            placed += amount
            contracts.append({"face":amount,"start":month,"matures":month+term,
                              "settles":month+term+delay,"interest":amount*rate*term//1000})
        outstanding = sum(x["face"] for x in contracts)
        receivable = sum(x["face"] for x in contracts if x["matures"]<=month)
        assert cash >= liquid and outstanding==previously_locked+placed
        capacity = min(cash-liquid,max(0,cash+outstanding-core))
        if mode=="payout" and month:
            paid = capacity
            cash -= paid
        assert cash>=liquid and min(income,principal_received,loss,placed,fees,outstanding,capacity)>=0
        assert placed%UNIT==0
        rows.append(dict(month=month,principal_received=principal_received,interest=income,fee=fees,
                         loss=loss,placed=placed,cash=cash,outstanding=outstanding,paid=paid,
                         core=cash+outstanding,past_maturity_unsettled=receivable,
                         transferable_once=capacity,halted=failure))
    total = Counter({k:sum(x[k] for x in rows) for k in ("paid","interest","fee","loss")})
    settled_net = total["interest"]-total["fee"]-total["loss"]
    final = rows[-1]
    assert core+settled_net == final["core"]+total["paid"]
    assert not any(x["placed"] for x in rows[10:])
    assert not any(x["placed"] and x["halted"] for x in rows)
    summary = dict(initial=initial,opening_core=core,opening_growth=growth,liquid_floor=liquid,
                   opening_demand_cash=rows[0]["cash"],opening_lock=rows[0]["placed"],
                   principal_due_after_horizon=final["outstanding"],
                   settled_interest=total["interest"],fees=total["fee"],principal_loss=total["loss"],
                   paid=total["paid"],net_including_paid=settled_net,closing_core_book=final["core"],
                   closing_core_cash=final["cash"],unwithdrawn_total=final["core"]+growth,
                   unwithdrawn_growth_wiped=final["core"],
                   cash_only_shortfall_to_core=max(0,core-final["cash"]),
                   payments_met=sum(x["paid"]>=TARGET for x in rows[1:]),
                   maximum_payment_shortfall=max(max(0,TARGET-x["paid"]) for x in rows[1:]),
                   max_paid=max(x["paid"] for x in rows),
                   positive_transfers=sum(x["paid"]>0 for x in rows),
                   first_roll_above_start=next((x["month"] for x in rows[1:] if
                       x["placed"]>rows[0]["placed"]//3),None))
    return {"rows":rows,"summary":summary}


def ledger():
    cases={f"{d}-{p}-base-{mode}":simulate(d,p,mode)
           for d in (8,40000) for p in (80,100) for mode in ("compound","control","payout")}
    for shock in ("fee","zero","delay","loss"):
        cases[f"40000-80-{shock}-compound"]=simulate(40000,80,shock=shock)
    return {"units":"USD cents","cases":cases}


if __name__=="__main__":
    print(json.dumps(ledger(),sort_keys=True))
