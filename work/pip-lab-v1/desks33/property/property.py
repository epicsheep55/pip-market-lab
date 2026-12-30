"""Synthetic whole-unit alternatives. Fractions are major ILS/USD amounts or ratios."""
from fractions import Fraction as F

START_FX, END_STRESS, RETAIN = F("3.50"), F("3.85"), F("0.995")
BROKER = F(".001")
SALE, ORIGINAL = F(".98"), F(200000)
LOAN, AMORT, INTEREST = F(100000), F(400), F(".005")
UPFRONT = ORIGINAL - LOAN + 20000
RENT, REPAIR, MAINT = F(1500), F(1500), F(300)
MINIMUM, INITIAL_NAV = 22, F(20)


def _start(budget, sale):
    if type(budget) is not int or budget <= 0 or type(sale) is not bool:
        raise ValueError("whole positive USD budget and explicit sale flag")
    return budget * START_FX * RETAIN


def _rate(stress, m):
    return END_STRESS if stress and m >= 7 else START_FX


def _usd(ils, rate):
    return ils * RETAIN / rate if ils >= 0 else ils / (rate * RETAIN)


def _mark(budget, ledger, sale):
    if not sale:
        return dict(status="open", ending_usd=None, gain_usd=None,
                    drawdown=None, peak_month=None, trough_month=None)
    peak = F(budget)
    peak_m = peak_month = trough_month = -1  # -1 is original USD, 0 is immediately after purchase.
    worst = F(0)
    for row in ledger:
        value = row["conditional_sale_usd"]
        if value > peak:
            peak, peak_m = value, row["month"]
        loss = (peak - value) / peak
        if loss > worst:
            worst, peak_month, trough_month = loss, peak_m, row["month"]
    end = ledger[-1]["conditional_sale_usd"]
    return dict(status="modeled", ending_usd=end, gain_usd=end-budget,
                drawdown=worst, peak_month=peak_month, trough_month=trough_month)


def _terms(budget, opening, required):
    floor = required / (START_FX * RETAIN)
    return dict(hypothetical=True, eligibility=None, actual_proceeds=None, budget_usd=budget,
                opening_ils=opening, required_ils=required, required_usd=floor,
                funding_gap_usd=max(F(0), floor-budget), income_target_months=0)


def _idle(data):
    return dict(data, status="idle", ending_usd=F(data["budget_usd"]), gain_usd=F(0),
                drawdown=F(0), ledger=[], retained_usd=F(data["budget_usd"]))


def direct(budget, vacant, stress=False, sale=True):
    """One fictional unit, vacancy first, bills before rent, no extra funding."""
    opening = _start(budget, sale)
    if type(vacant) is not int or not 0 <= vacant <= 12 or type(stress) is not bool:
        raise ValueError("vacant months 0 through 12 and explicit stress flag")
    principal, interest, before_rent_low, cash = LOAN, F(0), F(0), F(0)
    schedule = [(0, principal, F(0), cash, F(0), F(0))]
    for m in range(1,13):
        charge = principal * INTEREST
        interest += charge
        bills = charge + AMORT + MAINT + (REPAIR if m==3 else 0)
        cash -= bills
        before_rent_low = min(before_rent_low, cash)
        principal -= AMORT
        rent = RENT if m > vacant else F(0)
        cash += rent
        schedule.append((m, principal, charge, cash, rent, bills))
    reserve = -before_rent_low
    data = _terms(budget, opening, UPFRONT + reserve)
    data.update(minimum_reserve_ils=reserve, acquisition_ils=UPFRONT,
                vacant=vacant, stress=stress)
    if opening < UPFRONT + reserve:
        return _idle(data)
    ledger = []
    for m, debt, charge, cumulative, rent, bills in schedule:
        rate = _rate(stress,m)
        value = ORIGINAL * (F(".9") if stress and m>=7 else F(1))
        balance = opening - UPFRONT + cumulative
        wealth = _usd(balance + value * SALE - debt, rate) if sale else None
        ledger.append(dict(month=m, bills_ils=bills, financing_cost_ils=charge, rent_ils=rent,
                           cash_flow_ils=rent-bills, cash_balance_ils=balance, debt_ils=debt,
                           value_ils=value, ils_per_usd=rate, conditional_sale_usd=wealth))
    service_and_costs = sum(row["bills_ils"] for row in ledger)
    target_price = (budget * rate / RETAIN - balance + principal) / SALE
    data.update(_mark(budget, ledger, sale))
    data.update(ledger=ledger, monthly_rent_ils=RENT, interest_ils=interest,
                principal_paid_ils=LOAN-principal, ending_debt_ils=principal,
                annual_cash_ils=cash, operating_ils=MAINT*12+REPAIR,
                rent_needed_ils=service_and_costs/(12-vacant) if vacant<12 else None,
                breakeven_sale_ils=target_price,
                income_target_months=sum(_usd(row["cash_flow_ils"],row["ils_per_usd"]) >= 4000
                                         for row in ledger[1:]))
    return data


def listed(budget, mode="base", sale=True):
    """Whole shares, capital distributions reduce NAV and are never income."""
    opening = _start(budget, sale)
    if type(mode) is not str or mode not in ("base","capital","withheld","stress"):
        raise ValueError("unsupported mode")
    cost = INITIAL_NAV * (1 + BROKER)
    shares = opening // cost
    data = _terms(budget, opening, MINIMUM * cost)
    data.update(mode=mode, shares=0, receipt_ils=F(0), income_ils=F(0),
                returned_capital_ils=F(0), spent_ending_usd=F(budget))
    if shares < MINIMUM:
        return _idle(data)
    unspent = opening - cost*shares
    unit_income = F(".15") if mode in ("base","stress") else F(0)
    unit_capital = F(".2") - unit_income if mode!="withheld" else F(0)
    ledger = []
    nav, cash = INITIAL_NAV, F(0)
    for m in range(13):
        payment = m in (3,6,9,12)
        rate = _rate(mode=="stress",m)
        if mode=="stress" and m==7:
            nav -= 2
        income = unit_income*shares if payment else F(0)
        capital = unit_capital*shares if payment else F(0)
        nav -= capital / shares
        cash += income + capital
        price = nav * (F(".95") if mode=="stress" and m>=7 else F(1))
        disposition = (1-BROKER)*shares*price
        wealth = _usd(unspent+cash+disposition,rate) if sale else None
        ledger.append(dict(month=m, income_ils=income, capital_ils=capital,
                           receipts_ils=cash, nav_ils=nav, price_ils=price,
                           ils_per_usd=rate, conditional_sale_usd=wealth))
    target_price = (budget * rate / RETAIN - unspent - cash) / (shares*(1-BROKER))
    data.update(_mark(budget, ledger, sale))
    data.update(ledger=ledger, shares=shares, unspent_ils=unspent,
                income_ils=sum(row["income_ils"] for row in ledger),
                returned_capital_ils=sum(row["capital_ils"] for row in ledger),
                receipt_ils=cash, final_nav_ils=nav, final_price_ils=price,
                breakeven_price_ils=target_price,
                spent_ending_usd=_usd(unspent+disposition,rate) if sale else None,
                income_target_months=sum(_usd(row["income_ils"],row["ils_per_usd"]) >= 4000
                                         for row in ledger[1:]))
    return data
