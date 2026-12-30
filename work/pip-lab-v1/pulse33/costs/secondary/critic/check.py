"""Independent secondary-rate accounting. All inputs supplied by the caller."""
from datetime import date, timedelta
from fractions import Fraction as F
from itertools import product
import re


CLOSE = "ROUND_B1_CLOSE_4WK_2"
EQUIV = "ROUND_B1_YIELD_4WK_2"


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _fields(obj, want):
    _need(type(obj) is dict, "expected object")
    for key, val in want.items():
        _need(key in obj and type(obj[key]) is type(val) and obj[key] == val, key)


def _rate(rate):
    _need(type(rate) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", rate), "rate format")
    bps = F(rate) * 100
    _need(bps.denominator == 1 and 0 < bps < 10000, "annual basis points")
    return int(bps)


def _fraction(bps):
    return 1 - F(bps, 10000) * F(28, 360)


def _basis(facts):
    _fields(facts, dict(datekey="QUOTE_DATE"))
    _need({CLOSE, EQUIV, "QUOTE_DATE"} <= set(facts["tags"]), "unsupported schema")
    dates = set(facts["calendar"])
    _need(len(dates) == len(facts["calendar"]) == facts["entries"], "calendar coverage")
    seen = {}
    for row in facts["observations"]:
        d = row["day"]
        _need(d in dates and d not in seen, "absent or repeated quote date")
        bps, eq = [_rate(row["fields"].get(k)) for k in (CLOSE, EQUIV)]
        implied = (1 / _fraction(bps) - 1) * 10000 * F(365, 28)
        _need(abs(implied - eq) <= 3, "equivalent outside tolerance")
        seen[d] = bps, eq
    _need(len(seen) == 18, "incomplete observation set")
    schedule = []
    for i in range(9):
        start = date(2026, 2, 18) + timedelta(weeks=5*i)
        days = [(start + timedelta(weeks=j)).isoformat() for j in (0, 4, -1, -4)]
        _need(set(days) <= dates and set(days[2:]) <= seen.keys(), "missing paired observation")
        schedule.append(dict(start=days[0], maturity=days[1], lag_7_date=days[2],
                             lag_28_date=days[3], available=True))
    return schedule, seen


def _gross(face, bps):
    price = face * _fraction(bps)
    # Integer ceiling on the aggregate purchase, not on each $100 unit.
    price_cents = -(-price.numerator // price.denominator)
    return face - price_cents


def _least(predicate):
    low, high = 0, 1
    while not predicate(high):
        low, high = high, high * 2
    while low + 1 < high:
        mid = (low + high) // 2
        if predicate(mid):
            high = mid
        else:
            low = mid
    _need(not predicate(high-1) and predicate(high), "first qualifying integer")
    return high


def _face(cash, charge):
    # Reserve the full face before seeing the modeled issue cost.
    units = max(0, (cash - charge) // 10000)
    _need((not units or units*10000 + charge <= cash)
          and (units+1)*10000 + charge > cash, "quantity")
    return units * 10000


def _case(schedule, seen, initial, charge, lag):
    cash, rows, fees, gross = initial, [], 0, 0
    for slot in schedule:
        day = slot[f"lag_{lag}_date"]
        bps, eq = seen[day]
        face = _face(cash, charge)
        units = _least(lambda q: _gross(10000*q, bps) >= 2*charge)
        row = dict(start=slot["start"], maturity=slot["maturity"], observed=day,
                   discount_bps=bps, equivalent_bps=eq, funded=bool(face), face_cents=face,
                   debit_cents=0, idle_cents=cash, received_cents=None, gross_discount_cents=None,
                   net_cents=None, ending_cents=cash, break_even_bps=None, minimum_units=units)
        if face:
            hurdle = _least(lambda b: _gross(face, b) >= 2*charge)
            spread = _gross(face, bps)
            debit = face - spread + charge
            receipt = face - charge
            idle = cash - debit
            ending = idle + receipt
            _need(idle >= 0 and (ending >= cash) == (bps >= hurdle) == (face >= 10000*units),
                  "cash or hurdle contradiction")
            row.update(debit_cents=debit, idle_cents=idle, received_cents=receipt,
                       gross_discount_cents=spread, net_cents=ending-cash,
                       ending_cents=ending, break_even_bps=hurdle)
            fees += 2*charge
            gross += spread
            cash = ending
        rows.append(row)
    _need(cash - initial == gross - fees, "conservation")
    return dict(budget_cents=initial, fee_each_cents=charge, lag_days=lag,
                ending_cents=cash, net_cents=cash-initial, gross_discount_cents=gross,
                charges_cents=fees, modeled_terms=sum(r["funded"] for r in rows)), rows


def check(result, facts):
    """Return the number of term records covered across eight alternative ledgers."""
    _fields(result, dict(research_only=True, orders=0, study="treasury_secondary_proxy",
                         actual_eligibility=None, observations=18))
    schedule, seen = _basis(facts)
    _need(type(result.get("schedule")) is list and len(result["schedule"]) == 9, "nine terms")
    for got, expected in zip(result["schedule"], schedule):
        _fields(got, expected)
    pending = set(product((800, 4_000_000), (100, 500), (7, 28)))
    _need(type(result.get("cases")) is list and len(result["cases"]) == 8, "eight alternatives")
    n = 0
    for case in result["cases"]:
        _need(type(case) is dict, "case object")
        key = tuple(case.get(k) for k in ("budget_cents", "fee_each_cents", "lag_days"))
        _need(all(type(v) is int for v in key) and key in pending, "duplicate or unplanned case")
        pending.remove(key)
        totals, rows = _case(schedule, seen, *key)
        _fields(case, totals)
        _need(type(case.get("rows")) is list and len(case["rows"]) == 9, "row count")
        for got, expected in zip(case["rows"], rows):
            _fields(got, expected)
            n += 1
    return n


def substitution(facts):
    """Freeze correctly funded faces and fees. Change only the rate field."""
    schedule, seen = _basis(facts)
    totals, rows = _case(schedule, seen, 4_000_000, 100, 7)
    errors = [_gross(r["face_cents"], r["equivalent_bps"]) - r["gross_discount_cents"]
              for r in rows]
    return dict(higher=sum(d > 0 for d in errors), equal=errors.count(0),
                lower=sum(d < 0 for d in errors), overcredit_cents=sum(errors),
                correct_net_cents=totals["net_cents"], wrong_net_cents=totals["net_cents"] + sum(errors))


def first_fee_limit(facts, lag):
    """First term only. Recalculate affordable face at each candidate equal fee."""
    _need(lag in (7, 28), "lag")
    schedule, seen = _basis(facts)
    bps = seen[schedule[0][f"lag_{lag}_date"]][0]

    def change(charge):
        return _gross(_face(4_000_000, charge), bps) - 2*charge

    cap = _least(lambda charge: change(charge) < 0) - 1
    return cap, change(cap), change(cap + 1)
