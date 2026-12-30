"""Fictional engineering and collection schedule. No profiles, trade, or account I/O."""
from __future__ import annotations

PROFILE = (1000, 1100, 1400, 1650, 1800, 1950, 2050, 1950, 1600, 1400, 1100, 1000)
CAPEX = 5_400_000
LOAN = 2_700_000
UPKEEP = 6_000
REPAIR = 360_000
MONTHS = 120
TARGET = 400_000
RATES = (324,360,396)   # Agorot per USD
FX_IN = 3582           # 3.60 * 0.995 in thousandths
START = 4_000_000


def ceil_div(n, d):
    return -(-n//d)


def entry_need(local):
    return ceil_div(local*1000,FX_IN)


def to_ils(usd):
    return usd*FX_IN//1000


def to_usd(ils,rate):
    return ils*995//(rate*10)


def sale_floor(needed_usd, local, rate):
    """Net residual proceeds required in ILS before the modeled conversion cost."""
    return max(0,ceil_div(needed_usd*rate*10,995)-local)


def metered(use, variant):
    """Energy is split in hundredths of kWh. Money is rounded down each month."""
    for t in range(1,MONTHS+1):
        year, row = divmod(t-1, 12)
        output = PROFILE[row]
        if variant != "no-degrade":
            output = output*199**year//200**year
        repair = int(t==61 and variant!="no-repair") * REPAIR
        if repair:
            output = 0
        used = output*use
        exported = output*100-used
        yield {"month":t, "kwh":output, "used_hundredths":used, "export_hundredths":exported,
               "saved":used*60//100, "invoiced":exported*35//100,
               "upkeep":UPKEEP, "repair":repair}


def floor_price(consumed, cost):
    """Lowest integer agorot rate that repays all local outlays on collected exports."""
    def total(rate):
        return sum(q*rate//100 for q in consumed)
    if not any(consumed):
        return None
    bottom, top = -1,1
    while total(top)<cost:
        top *= 2
    while top-bottom>1:
        mid=(bottom+top)//2
        if total(mid)>=cost:
            top=mid
        else:
            bottom=mid
    assert total(top-1)<cost<=total(top)
    return top


def recovery(rows,key):
    hit = next((x["month"] for x in rows if x[key]>=0), None)
    stable = next((t+1 for t in range(len(rows)) if min(x[key] for x in rows[t:])>=0),None)
    return {"first":hit,"through_end":stable}


def scenario(use, funding, variant="base", dollars=40000):
    if type(use) is not int or use not in (30,75) or funding not in ("cash","loan") \
            or variant not in ("base","no-degrade","no-repair","missed") \
            or type(dollars) is not int or dollars not in (8,40000):
        raise ValueError("use a declared case")
    start = dollars*100
    debt = LOAN if funding=="loan" else 0
    requested = 1_250_000 if debt else 2_000_000
    equity = CAPEX-debt
    entry = dict(start_usd=start, setup_usd=requested, equity_ils=equity,
                 minimum_equity_usd=entry_need(equity),
                 equity_shortfall_usd=max(0,entry_need(equity)-start))
    if start<requested:
        return {"entry":entry,"status":"blocked_before_fx","cash_usd":start,"rows":[]}
    local = to_ils(requested)-equity
    idle = start-requested
    entry["local_reserve_ils"] = local
    entry["idle_usd"] = idle
    assert local >= 0
    unpaid_path = local
    low_water = local
    accumulated_cash = -CAPEX
    avoided = 0
    rows, eligible = [], []
    missed = 0
    for record in metered(use,variant):
        t = record["month"]
        maturing = rows[t-3] if t>=3 else None
        incoming = maturing["invoiced"] if maturing is not None else 0
        if t==9 and variant=="missed":
            missed = incoming
            incoming = 0
        elif maturing is not None:
            eligible.append(maturing["export_hundredths"])
        interest = debt//200
        amortization = min(45000,debt)
        debt -= amortization
        earned_cash = incoming - record["upkeep"] - record["repair"] - interest
        accumulated_cash += earned_cash
        avoided += record["saved"]
        net = earned_cash-amortization
        unpaid_path += net
        low_water = min(low_water,unpaid_path)
        gap = max(0,-(local+net))
        dollars_in = entry_need(gap)
        if idle<dollars_in:
            return {"entry":entry, "status":"unfunded", "month":t, "rows":rows}
        if dollars_in:
            assert to_ils(dollars_in-1)<gap<=to_ils(dollars_in)
        local += net+to_ils(dollars_in)
        idle -= dollars_in
        assert local>=0 and idle>=0 and debt>=0
        # This is a favorable current-month conversion ceiling, not a withdrawal.
        ceiling = to_usd(max(0,net),360)
        row = record | dict(received=incoming, interest=interest, principal=amortization, debt=debt,
            topup_usd=dollars_in, topup_ils=to_ils(dollars_in), idle_usd=idle, local_ils=local,
            cumulative_cash=accumulated_cash, cumulative_benefit=accumulated_cash+avoided,
            cash_ceiling_usd=ceiling)
        rows.append(row)
    assert not debt and len(rows)==MONTHS
    totals = {k:sum(r[k] for r in rows) for k in
              ("kwh","used_hundredths","export_hundredths","saved","invoiced","received",
               "upkeep","repair","interest","principal","topup_usd","topup_ils")}
    pending = sum(r["invoiced"] for r in rows[-2:])
    assert totals["invoiced"]==totals["received"]+pending+missed
    assert totals["principal"]==CAPEX-equity
    assert local==to_ils(requested)+totals["topup_ils"]+accumulated_cash
    cost = CAPEX+totals["upkeep"]+totals["repair"]+totals["interest"]
    assert cost+accumulated_cash==totals["received"]
    end = {}
    for fx in RATES:
        current = idle+to_usd(local,fx)
        needed = sale_floor(start-idle,local,fx)
        assert idle+to_usd(local+needed,fx)>=start
        assert needed==0 or idle+to_usd(local+needed-1,fx)<start
        end[f"{fx//100}.{fx%100:02d}"] = dict(end_usd=current,cash_change_usd=current-start,
            required_sale_ils=needed)
    totals.update(
        pending=pending, defaulted=missed, cash_after_costs_ils=accumulated_cash,
        with_savings_ils=accumulated_cash+avoided,
        bill_comparison_usd=avoided*100//360,
        with_savings_usd=end["3.60"]["cash_change_usd"]+avoided*100//360,
        cash_recovery=recovery(rows,"cumulative_cash"),benefit_recovery=recovery(rows,"cumulative_benefit"),
        first_topup=next((r["month"] for r in rows if r["topup_usd"]),None),
        max_deficit_ils=max(0,-low_water), export_threshold_agorot=floor_price(eligible,cost),
        closing_cash_ils=local, ending_debt_ils=debt, idle_usd=idle, exits=end,
        yr1_max_cash_ceiling_usd=max(x["cash_ceiling_usd"] for x in rows[:12]),
        yr1_target_months=sum(x["cash_ceiling_usd"]>=TARGET for x in rows[:12]),
        yr1_spendable_after_capital_months=sum(x["cumulative_cash"]>0 and
                                                  x["cash_ceiling_usd"]>0 for x in rows[:12]))
    return {"entry":entry,"status":"illustration","rows":rows,"totals":totals}


def ledger():
    return dict(units="USD cents and ILS agorot, energy as marked",
        cases={f"{use}-{funding}-{test}":scenario(use,funding,test) for use in (30,75)
               for funding in ("cash","loan") for test in ("base","no-degrade","no-repair","missed")},
        small={funding:scenario(30,funding,dollars=8) for funding in ("cash","loan")})
