"""Independent cash and strict opening checks for the fictional comparison."""
from fractions import Fraction


def evaluate(c):
    """Return the signed mark margin in microdollars before any rent release."""
    for field in ("principal", "back", "entry", "exit", "rent", "cap", "floor"):
        if type(c.get(field)) is not int or c[field] < 0:
            raise ValueError("Missing or invalid whole amount: " + field)
    if not c["principal"] or not c["back"]:
        raise ValueError("Principal and minimum return must be positive")
    for field in ("sol", "usdc"):
        if type(c.get(field)) is not Fraction or c[field] <= 0:
            raise ValueError("Missing or invalid conversion: " + field)

    unit = c["sol"] / 1_000
    value_rate = min(1, c["usdc"])
    valued = c["principal"] * value_rate
    paid = c["principal"] * max(1, c["usdc"])
    debit = paid + (c["entry"] + c["rent"]) * unit
    proceeds = c["back"] * value_rate
    upper = Fraction(97, 100) * valued
    mark = min(upper, proceeds) - c["exit"] * unit
    margin = mark - Fraction(85, 100) * debit
    return dict(fits=debit <= c["cap"] and valued >= c["floor"],
                opening=margin > 0, margin=margin, clipped=proceeds > upper)


def tests():
    """Check synthetic boundary values without any archived quotations."""
    base = dict(principal=500_000, units=7, back=438_500, size=165, bridge="none",
                rent=50_000, entry=50_000, exit=50_000, cap=620_000, floor=420_000,
                sol=Fraction(100), usdc=Fraction(1))
    # In this example a lamport is 0.1 microdollars. The debit is 510,000
    # and the strict threshold 433,500, exactly the mark after the exit fee.
    cases = (
        ({}, True, False, 0, False),
        (dict(back=438_499), True, False, -1, False),
        (dict(back=438_501), True, True, 1, False),
        (dict(rent=49_999), True, True, Fraction(17, 200), False),
        (dict(rent=50_001), True, False, Fraction(-17, 200), False),
        (dict(back=484_999), True, True, 46_499, False),
        (dict(back=485_000), True, True, 46_500, False),
        (dict(back=485_001), True, True, 46_500, True),
        (dict(back=600_000, rent=1_150_000), True, False, -47_000, True),
        (dict(back=600_000, rent=1_150_001), False, False, -47_000-Fraction(17, 200), True),
        (dict(back=600_000, usdc=Fraction(21, 25)), True, False, -31_100, True),
        (dict(back=600_000, usdc=Fraction(83, 100)), False, False, -35_950, True),
        (dict(back=600_000, usdc=Fraction(11, 10)), True, True, 4_000, True),
        (dict(back=480_000, usdc=Fraction(9, 10)), True, False, -6_500, False),
    )
    for changes, fits, opening, margin, clipped in cases:
        actual = evaluate(dict(base, **changes))
        assert type(actual["margin"]) is Fraction
        assert actual["fits"] is fits and actual["opening"] is opening
        assert actual["margin"] == margin and actual["clipped"] is clipped

    bad = (dict(back=None), dict(back=0), dict(back=True), dict(rent=-1),
           dict(sol=Fraction(0)), dict(usdc=None))
    for changes in bad:
        try:
            evaluate(dict(base, **changes))
        except ValueError:
            continue
        raise AssertionError("Accepted an invalid mark, charge or conversion")
    return len(cases) + len(bad)
