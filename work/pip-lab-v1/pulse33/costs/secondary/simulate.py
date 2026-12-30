"""Lagged four-week reference rates. Only archived observations, no market execution."""
from datetime import date, timedelta
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PIN = {
    "Plan.md":"f09cce0dc1101f6edbaecdcd3cb6354dda9e350005edb0ad32fc28e1c327f8eb",
    "Details.md":"d83325edcd2ce4f5e4b7b2fc936bfa4853114a6ecf940736e8a0195776057846",
    "rates/Receipt.json":"362cc44f2a07cd5d5a92f57a687c7b1126526295e7cd6425ffdd989be54c39c8",
    "rates/Facts.json":"a0a6a05af123df4ed174527133b8a7b67c30d57e1b3ef059b28668180f82aab3",
}
DAYS, DENOM, UNIT, TARGET = 28, 3_600_000, 10_000, 400_000
LAGS = (7,28)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read():
    for name, expected in PIN.items():
        require(sha256((ROOT/name).read_bytes()).hexdigest() == expected, "Changed "+name)
    facts = json.loads((ROOT/"rates/Facts.json").read_bytes())
    receipt = json.loads((ROOT/"rates/Receipt.json").read_bytes())
    require(receipt["http"]==200 and receipt["status"]=="retained" and receipt["requests"]==1 and
            receipt["facts_sha256"]==PIN["rates/Facts.json"] and facts["plan_sha256"]==PIN["Plan.md"],
            "Receipt or plan mismatch")
    return facts,receipt


def rates(row):
    try:
        discount, equivalent = (Fraction(row["fields"][key])*100
            for key in ("ROUND_B1_CLOSE_4WK_2","ROUND_B1_YIELD_4WK_2"))
    except (KeyError,ValueError,ZeroDivisionError,TypeError):
        return None
    if not (0 < discount < equivalent and discount.denominator == 1 and equivalent.denominator == 1
            and discount*DAYS < DENOM):
        return None
    # Test the unit mapping using 365-day simple annualization of a 28-day proxy.
    implied = 365 * 10000 * discount / (DENOM-discount*DAYS)
    return (int(discount),int(equivalent)) if abs(equivalent-implied) <= 3 else None


def schedule(facts):
    calendar = facts["calendar"]
    require(facts["datekey"]=="QUOTE_DATE" and calendar==sorted(set(calendar)) and
            len(calendar)==facts["entries"], "Duplicate or malformed calendar")
    for stamp in calendar:
        dt=date.fromisoformat(stamp)
        require(stamp==dt.isoformat() and dt.year==2026, "Unexpected date")
    prices = {}
    for item in facts["observations"]:
        stamp=item["day"]
        require(stamp not in prices, "Repeated observation")
        prices[stamp]=rates(item)
    slots=[]
    for i in range(9):
        opening = date(2026,2,18) + timedelta(days=35*i)
        end = str(opening+timedelta(days=DAYS))
        d7,d28=(str(opening-timedelta(days=lag)) for lag in LAGS)
        valid = all(d in calendar for d in (str(opening),end,d7,d28)) and all(
            prices.get(d) is not None for d in (d7,d28))
        require(not slots or slots[-1]["maturity"] < str(opening), "Capital overlap")
        slots.append(dict(start=str(opening), maturity=end, lag_7_date=d7, lag_28_date=d28,
                          available=valid))
    return slots,prices


def ceil_ratio(numerator, denominator):
    return -(-numerator // denominator)


def period(slot, pair, cash, charge, lag):
    require(type(cash) is int and cash>=0 and type(charge) is int and charge>0 and lag in LAGS,
            "Unsupported cash terms")
    observed = slot[f"lag_{lag}_date"]
    discount, equivalent = pair if pair else (None,None)
    valid = slot["available"] and pair is not None
    face = max(0, (cash-charge)//UNIT) * UNIT if valid else 0
    minimum = ceil_ratio(2 * charge * DENOM, UNIT*discount*DAYS) if valid else None
    output = dict(start=slot["start"], maturity=slot["maturity"], observed=observed,
                  discount_bps=discount, equivalent_bps=equivalent, opening_cents=cash,
                  funded=face>0, face_cents=face, debit_cents=0, idle_cents=cash, received_cents=None,
                  gross_discount_cents=None, net_cents=None, ending_cents=cash, break_even_bps=None,
                  minimum_units=minimum, reason=None if face else "minimum" if valid else "missing")
    if not face:
        return output
    gross = (face*discount*DAYS)//DENOM
    debit = face-gross+charge
    idle = cash-debit
    recovered = face-charge
    ending = idle+recovered
    require(0<debit<=cash and face+charge<=cash<face+charge+UNIT and
            recovered>0 and ending-cash==gross-2*charge, "Cash invariant")
    hurdle = ceil_ratio(2*charge*DENOM, face*DAYS)
    output.update(debit_cents=debit, idle_cents=idle, received_cents=recovered,
                  gross_discount_cents=gross, net_cents=ending-cash, ending_cents=ending,
                  break_even_bps=hurdle)
    return output


def account(slots, rates_by_date, budget, lag, fee):
    cash = budget
    sequence, monthly = [], {}
    for slot in slots:
        observed=slot[f"lag_{lag}_date"]
        row=period(slot,rates_by_date.get(observed),cash,fee,lag)
        sequence.append(row)
        cash=row["ending_cents"]
        if row["funded"]:
            key=row["maturity"][:7]
            monthly[key]=monthly.get(key,0)+row["net_cents"]
    funded=[x for x in sequence if x["funded"]]
    gross=sum(x["gross_discount_cents"] for x in funded)
    paid=2*len(funded)*fee
    require(cash-budget == gross-paid == sum(monthly.values()),"Paid and idle cash")
    hurdles=None
    if funded:
        face=max(x["face_cents"] for x in funded)
        hurdles=ceil_ratio((TARGET+2*fee)*DENOM,face*DAYS)
    return dict(budget_cents=budget,fee_each_cents=fee,lag_days=lag,rows=sequence,
                ending_cents=cash,net_cents=cash-budget,gross_discount_cents=gross,charges_cents=paid,
                modeled_terms=len(funded),blocked_minimum=sum(x["reason"]=="minimum" for x in sequence),
                gaps=sum(x["reason"]=="missing" for x in sequence),monthly_gain_cents=monthly,
                months_at_target=sum(g>=TARGET for g in monthly.values()),
                target_minimum_bps_best_face=hurdles)


def run():
    facts,receipt=read()
    slots,quotes=schedule(facts)
    cases=[account(slots,quotes,budget,lag,fee) for budget in (800,4_000_000)
           for fee in (100,500) for lag in LAGS]
    return dict(study="treasury_secondary_proxy",research_only=True,orders=0,actual_eligibility=None,
                observed_purchases=0,observed_payments=0,observations=sum(q is not None for q in quotes.values()),
                source=dict(url=receipt["url"],receipt_utc=receipt["received_utc"],
                            sha256=receipt["sha256"],first=facts["calendar"][0],last=facts["calendar"][-1],
                            quote_dates=facts["entries"],kind="dated secondary reference rates"),
                assumptions=dict(currency="USD",unit_cents=UNIT,holding_days=DAYS,
                                 target_cents=TARGET,fees_hypothetical=True,instruments_synthetic=True,
                                 same_security_as_quote=False,known_release_time=False),
                schedule=slots,cases=cases,
                cash_control=[dict(budget_cents=b,ending_cents=b,net_cents=0) for b in (800,4_000_000)])


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True, allow_nan=False))
