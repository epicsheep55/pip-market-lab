"""PIP-390. Exact USD totals on a fixed path, with rates in percentage points."""

from fractions import Fraction


def measure(gross, net, fees, drag, principal):
    """Use cumulative adjusted purchase principal before fees as the rate base."""
    amounts = (gross, net, fees, drag, principal)
    if any(type(value) is not Fraction for value in amounts):
        raise ValueError("all five amounts must be Fraction USD")
    if min(fees, drag, principal) < 0:
        raise ValueError("negative fees, drag or principal")
    if not principal and any(amounts):
        raise ValueError("an empty ledger cannot contain costs or returns")
    expense = fees + drag
    if gross - expense != net:
        raise ValueError("gross less fees and price effects must equal net")
    gap = expense - gross
    deficit = max(Fraction(0), -gross)
    needed = max(Fraction(0), gap)

    def percent(value):
        return 100 * value / principal if principal else None

    return dict(expense=expense, deficit=deficit, gap=gap, needed=needed,
                fee_pct=percent(fees), drag_pct=percent(drag),
                hurdle_pct=percent(expense), gross_pct=percent(gross),
                exceeds=needed > expense)


def tests():
    """Synthetic controls with precomputed dollar amounts and percentage points."""
    F = Fraction
    money = ("expense", "deficit", "gap", "needed")
    rates = ("fee_pct", "drag_pct", "hurdle_pct", "gross_pct")
    # Each row supplies amounts in cents, expected dollar fields in cents,
    # expected rates as percentage points, then the strict friction comparison.
    controls = (
        ((0, 0, 0, 0, 0), (0, 0, 0, 0), None, False),
        ((9, 4, 2, 3, 200), (5, 0, -4, 0), (1, "3/2", "5/2", "9/2"), False),
        ((5, 0, 2, 3, 200), (5, 0, 0, 0), (1, "3/2", "5/2", "5/2"), False),
        ((1, -4, 2, 3, 200), (5, 0, 4, 4), (1, "3/2", "5/2", "1/2"), False),
        ((0, -5, 2, 3, 200), (5, 0, 5, 5), (1, "3/2", "5/2", 0), False),
        ((-1, -6, 2, 3, 200), (5, 1, 6, 6), (1, "3/2", "5/2", "-1/2"), True),
        ((-1, -1, 0, 0, 300), (0, 1, 1, 1), (0, 0, 0, "-1/3"), True),
        ((0, 0, 0, 0, 300), (0, 0, 0, 0), (0, 0, 0, 0), False),
        ((3, -2, 1, 4, 1500), (5, 0, 2, 2), ("1/15", "4/15", "1/3", "1/5"), False),
    )
    for values, expected_cash, expected_rates, exceeds in controls:
        actual = measure(*(F(x, 100) for x in values))
        expected = {k: F(x, 100) for k, x in zip(money, expected_cash, strict=True)}
        expected.update(dict.fromkeys(rates) if expected_rates is None else
                        {k: F(x) for k, x in zip(rates, expected_rates, strict=True)})
        expected["exceeds"] = exceeds
        if actual != expected or any(type(actual[k]) is not type(v) for k, v in expected.items()):
            raise AssertionError((values, expected, actual))

    # A sub-microdollar sign must survive even when the cost is much larger.
    delta = F(1, 10**31)
    tiny = measure(-delta, -1 - delta, F(1), F(0), F(99))
    if tiny["needed"] != 1 + delta or not tiny["exceeds"] or tiny["deficit"] != delta:
        raise AssertionError("premature rounding at zero gross")

    invalid = [
        (F(0), -delta, F(0), F(0), F(2)),   # inconsistent by one exact unit
        (F(0), F(1), F(-1), F(0), F(2)),
        (F(0), F(1), F(0), F(-1), F(2)),
        (F(0), F(0), F(0), F(0), F(-1)),
        (F(1), F(0), F(1), F(0), F(0)),    # balances but no principal
        (F(1), F(1), F(0), F(0), F(0)),
    ]
    for index, wrong in enumerate((None, False, 0, "0", None)):
        case = [F(0)] * 5
        case[index] = wrong
        invalid.append(tuple(case))
    for amounts in invalid:
        try:
            measure(*amounts)
        except ValueError:
            continue
        raise AssertionError(("accepted invalid ledger", amounts))
    return len(controls) + 1 + len(invalid)
