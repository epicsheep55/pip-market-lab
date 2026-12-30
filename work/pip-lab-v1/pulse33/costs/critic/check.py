"""Independent integer-unit replay. No file, data-provider or project imports."""
from datetime import date
from fractions import Fraction as F
from math import isfinite, lcm

CAPITAL = 4_000_000
TARGET = 400_000


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _validate_marks(marks):
    _require(type(marks) is list and len(marks) == 139, "month coverage")
    days, px = [], []
    for i, item in enumerate(marks):
        _require(type(item) in (tuple, list) and len(item) == 2, "mark shape")
        d, s = item
        _require(type(d) is str and type(s) is str, "mark strings")
        day = date.fromisoformat(d)
        _require(day.isoformat() == d and day.year * 12 + day.month == 2015 * 12 + i,
                 "calendar gap or repeated month")
        value = float(s)
        _require(isfinite(value) and value > 0 and repr(value) == s, "missing or noncanonical mark")
        days.append(d[:7])
        px.append(F(s))
    _require(marks[0][0] == "2014-12-31", "opening session")
    return days, px


def _paths(marks):
    days, px = _validate_marks(marks)
    spans = {"full": (0, 138), "early": (0, 72), "late": (72, 138), "2026-H1": (132, 138)}
    for year in range(2015, 2026):
        j = (year - 2015) * 12
        spans[str(year)] = (j, j + 12)
    for name, (i, j) in spans.items():
        yield name, days[i:j+1], _units(px[i:j+1])
    # Earliest maximum. Rebuild the entire path from monthly ratios with one erased.
    ratios = [b / a for a, b in zip(px, px[1:])]
    ratios[ratios.index(max(ratios))] = F(1)
    altered = [px[0]]
    for ratio in ratios:
        altered.append(altered[-1] * ratio)
    yield "full_without_best", days, _units(altered)


def _units(prices):
    scale = lcm(*(p.numerator for p in prices))
    return [scale // p.numerator * p.denominator for p in prices]


def _charge(gross, bps):
    whole, part = divmod(gross * bps, 10_000)
    return 100 + whole + int(bool(part))


def _liquidate(units, per_cent, bps):
    gross = units // per_cent
    fee = _charge(gross, bps)
    _require(gross >= fee, "unsupported sale below fee")
    return gross - fee, fee


def _spend(budget, bps):
    low, high = 0, budget
    while low < high:
        mid = (low + high + 1) // 2
        if mid + _charge(mid, bps) <= budget:
            low = mid
        else:
            high = mid - 1
    fee = _charge(low, bps)
    return dict(gross_cents=low, fee_cents=fee, idle_cents=budget-low-fee)


def _gross(bill, bps):
    if bill == 0:
        return 0
    # The smallest fixed point includes the commission on the commission.
    gross = bill
    while gross - _charge(gross, bps) < bill:
        gross = bill + _charge(gross, bps)
    _require(gross - _charge(gross, bps) == bill and
             gross - 1 - _charge(gross - 1, bps) < bill, "nonminimal partial sale")
    return gross


def _hold(units, w, idle, bps):
    values = [idle + _liquidate(units, weight, bps)[0] for weight in w]
    moves = [after - before for before, after in zip([CAPITAL] + values[1:-1], values[1:])]
    # Independent ordered-peak reconstruction. Cash and the opening liquidation
    # both enter the drawdown, but only calendar months count toward losses.
    candidates = [CAPITAL] + values
    fall = max(F(peak - low, peak) for i, peak in enumerate(candidates)
               if peak > 0 for low in (min(candidates[i:]),))
    ppm = -((-fall.numerator * 1_000_000) // fall.denominator)
    return dict(ending_cents=values[-1], net_cents=values[-1]-CAPITAL,
                loss_months=sum(v < 0 for v in moves), worst_change_cents=min(moves),
                max_drawdown_ppm=ppm, sale_fee_cents=_liquidate(units, w[-1], bps)[1])


def _target(units, w, days, idle, bps):
    gross = _gross(TARGET, bps)
    fees = 0
    for m in range(1, len(w)):
        if m == len(w)-1 or units < gross * w[m]:
            sold, fee = _liquidate(units, w[m], bps)
            cash = idle + sold
            paid = m - 1 + int(cash >= TARGET)
            if cash >= TARGET:
                cash -= TARGET
            return dict(paid_months=paid, first_miss=days[paid+1] if paid+1 < len(days) else None,
                        ending_cents=cash, sale_fees_cents=fees+fee)
        units -= gross * w[m]
        fees += gross - TARGET
    raise AssertionError("empty path")


def _maximum(units, w, idle, bps, every):
    def survives(bill):
        held = units
        gross = _gross(bill, bps)
        for i in range(1, len(w)):
            final = i == len(w)-1
            if not final:
                held -= gross * w[i]
                if held <= 0:
                    return False
            if final or every:
                # A full redemption is only hypothetical at nonterminal dates.
                value = held // w[i]
                if value + idle < CAPITAL + _charge(value, bps) + (bill if final else 0):
                    return False
        return True

    if not survives(0):
        return None
    # A first payment cannot exceed all pre-fee assets at month 1.
    low, high = 0, units // w[1] + idle + 1
    while high - low > 1:
        mid = (low + high) // 2
        if survives(mid):
            low = mid
        else:
            high = mid
    _require(survives(low) and not survives(low + 1), "adjacent payment limit")
    return low


def _expected(marks):
    for window, days, w in _paths(marks):
        for bps in (5, 20):
            minimum = 2500 + _charge(2500, bps)
            if window == "full":
                yield dict(budget_cents=800, fee_bps=bps, window=window, months=len(w)-1,
                           eligible_model=False, minimum_debit_cents=minimum,
                           entry=None, hold=None, target=None, limit_end_cents=None, limit_every_cents=None)
            entry = _spend(CAPITAL, bps)
            idle = entry["idle_cents"]
            units = entry["gross_cents"] * w[0]
            yield dict(budget_cents=CAPITAL, fee_bps=bps, window=window, months=len(w)-1,
                       eligible_model=True, minimum_debit_cents=minimum, entry=entry,
                       hold=_hold(units, w, idle, bps), target=_target(units, w, days, idle, bps),
                       limit_end_cents=_maximum(units, w, idle, bps, False),
                       limit_every_cents=_maximum(units, w, idle, bps, True))


def _fields(actual, expected, path):
    if type(expected) is dict:
        _require(type(actual) is dict, path)
        for name, value in expected.items():
            _require(name in actual, path + "." + name)
            _fields(actual[name], value, path + "." + name)
    else:
        _require(type(actual) is type(expected) and actual == expected, path)


def _finite(obj):
    if type(obj) is dict:
        for key, value in obj.items():
            _require(type(key) is str, "non-JSON key")
            _finite(value)
    elif type(obj) is list:
        for x in obj:
            _finite(x)
    elif type(obj) is float:
        _require(isfinite(obj), "nonfinite result")
    else:
        _require(obj is None or type(obj) in (str, int, bool), "non-JSON value")


def check(result, marks):
    """Return the number of verified case records, not independent market samples."""
    _finite(result)
    _fields(result, dict(research_only=True, orders=0), "run")
    rows = result.get("cases")
    _require(type(rows) is list and len(rows) == 34, "exactly 34 cases")
    key = lambda row: (row["budget_cents"], row["fee_bps"], row["window"])
    expected = {key(r): r for r in _expected(marks)}
    for row in rows:
        _require(type(row) is dict and type(row.get("budget_cents")) is int and
                 type(row.get("fee_bps")) is int and type(row.get("window")) is str, "case key")
        k = key(row)
        _require(k in expected, "duplicate or unsupported case")
        _fields(row, expected.pop(k), str(k))
    _require(not expected, "case omitted")
    return len(rows)
