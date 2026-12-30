"""Strict gain bound only. No supposition about funding or future lots."""
from decimal import Decimal, localcontext


def _decimal(amount, places):
    """Reattach the decimal point without applying ambient precision."""
    return Decimal((int(amount < 0), Decimal(abs(amount)).as_tuple().digits, -places))


def bound(cash: Decimal, fee_micro: int) -> dict:
    """Largest failure count with a strictly positive final gain at a positive fee."""
    if type(cash) is not Decimal or not cash.is_finite():
        raise ValueError("finite recorded cash required")
    if type(fee_micro) is not int or fee_micro <= 0:
        raise ValueError("a finite ceiling requires a positive whole-micro charge")
    places = max(6, -cash.as_tuple().exponent)
    scale = 10 ** places
    numerator, denominator = cash.as_integer_ratio()
    net = numerator * (scale // denominator) - 8 * scale
    charge = fee_micro * (scale // 1000000)
    original = _decimal(net, places)
    if net <= 0:
        return dict(gain_max=None, gain_first=0, net=original, margin=None)
    # One smallest recorded unit must survive, even if the quotient is integral.
    maximum = (net - 1) // charge
    left = net - maximum * charge
    assert 0 < left <= charge
    return dict(gain_max=maximum, gain_first=maximum + 1,
                net=original, margin=_decimal(left, places))


def tests() -> int:
    D = Decimal
    assert bound(D("8.0012"), 600) == dict(
        gain_max=1, gain_first=2, net=D(".0012"), margin=D(".0006"))
    assert bound(D("8.030000"), 30000)["gain_max"] == 0
    assert bound(D("8.000001"), 600)["gain_first"] == 1
    assert bound(D("8.099999"), 30000)["margin"] == D(".009999")
    for cash, loss in (("8", "0"), ("7.999999", "-.000001"), ("0", "-8"), ("-1", "-9")):
        assert bound(D(cash), 600) == dict(
            gain_max=None, gain_first=0, net=D(loss), margin=None)
    with localcontext() as ctx:
        ctx.prec = 3
        above = bound(D("8.0012" + "0" * 75 + "1"), 600)
        below = bound(D("8.0011" + "9" * 76), 600)
        assert above["gain_max"] == 2 and above["margin"] == D("1e-80")
        assert below["gain_first"] == 2 and below["margin"] == D(".0005" + "9" * 76)
        assert above["net"] == D(".0012" + "0" * 75 + "1")
        assert bound(D("8E+1"), 1)["gain_max"] == 71999999
    invalid = [(D("NaN"), 600), (D("Infinity"), 600), (None, 600),
               (D(9), 0), (D(9), -1), (D(9), True), (D(9), None)]
    for args in invalid:
        try:
            bound(*args)
        except ValueError:
            continue
        raise AssertionError("invalid finite-bound inputs accepted")
    return 12 + len(invalid)
