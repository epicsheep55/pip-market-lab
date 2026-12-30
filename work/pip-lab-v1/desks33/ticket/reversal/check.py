"""US-only inverse inequalities for the frozen synthetic tickets. All money in cents."""


def _fee(g):
    return max(5, (g + 999) // 1000)


def _receipt(g):
    return g - _fee(g)


def _fields(row, **expected):
    for name, value in expected.items():
        assert type(row[name]) is type(value) and row[name] == value, (name, row[name], value)


def _thresholds(row, units, debit):
    for name, target in (("be", debit), ("positive", debit + 1)):
        # g - max(5, ceil(g/1000)) >= target iff both inequalities hold.
        gross = max(target + 5, (1000 * target + 998) // 999)
        price = (1000 * gross + units - 1) // units
        _fields(row, **{name + "_gross": gross, name + "_price": price})
        # A one-cent ticket change differs from a one-cent share price change.
        for shift in (-1, 0, 1):
            assert (_receipt(gross + shift) >= target) == (shift >= 0)
            quoted = units * (price + shift) // 1000
            assert (_receipt(quoted) >= target) == (shift >= 0)


def _case(ticket, budget, mode, closed=True):
    row = ticket("US", budget, mode, closed)
    step, minimum, floor = (1, 10, 105) if mode == "standard" else (1000, 1000, 10010)
    # 10u + max(5, ceil(u/100)) <= B. Solve both bounds before aligning the step.
    possible = min((budget - 5) // 10, 100 * budget // 1001)
    u = possible - possible % step
    _fields(row, min_budget=floor, units=u if u >= minimum else 0)
    if u < minimum:
        _fields(row, status="ineligible", debit=None, recovery=None, net=None,
                buy_gross=None, sell_gross=None, buy_fee=None, sell_fee=None,
                be_gross=None, be_price=None, positive_gross=None, positive_price=None)
        return
    debit = 10 * u + _fee(10 * u)
    more = 10 * (u + step)
    assert debit <= budget < more + _fee(more)
    _fields(row, buy_gross=10 * u, buy_fee=_fee(10 * u), debit=debit)
    if not closed:
        _fields(row, status="open", recovery=None, net=None, sell_gross=None, sell_fee=None)
        return
    sold = 1007 * u // 100
    net = _receipt(sold) - debit
    _fields(row, sell_gross=sold, sell_fee=_fee(sold), recovery=_receipt(sold), net=net,
            status="gain" if net > 0 else "loss" if net < 0 else "flat")
    _thresholds(row, u, debit)


def check(ticket):
    """Count distinct calls, including synthetic limit tests, never trades."""
    standard = (104, 105, 800, 804, 805, 4_000_000, 1425, 1434, 1435, 1575,
                1584, 1585, 4965, 4975, 4995, 5004, 5005, 5015, 5016)
    whole = (800, 10_009, 10_010, 4_000_000)
    for budget in standard:
        _case(ticket, budget, "standard")
    for budget in whole:
        _case(ticket, budget, "whole")
    _case(ticket, 800, "standard", False)
    assert [_receipt(g) for g in (4999, 5000, 5001, 5002)] == [4994, 4995, 4995, 4996]
    return len(standard) + len(whole) + 1
