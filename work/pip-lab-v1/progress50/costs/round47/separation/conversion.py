"""Translate a net USD gap at unchanged sale count and 0.1% exit commission."""
from fractions import Fraction


def convert(sales: int, principal: Fraction, needed: Fraction) -> dict:
    """Return pre-commission USD, cents per sale and percentage points of principal."""
    if type(sales) is not int or sales < 0:
        raise ValueError('Expected a nonnegative whole sale count')
    if any(type(v) not in (int, Fraction) or v < 0 for v in (principal, needed)):
        raise ValueError('Expected explicit nonnegative exact amounts')
    if sales == 0:
        if principal or needed:
            raise ValueError('An empty ledger cannot have principal or a sale shortfall')
        return dict(priced_amount=Fraction(0), priced_cents=None, priced_pct=None)
    if not principal:
        raise ValueError('Closed sales require positive cumulative purchase principal')
    # The fixed charge is already in the original shortfall. With no new
    # orders, only the incremental sale commission affects the conversion.
    amount = Fraction(needed) * Fraction(1000, 999)
    return dict(priced_amount=amount, priced_cents=100*amount/sales,
                priced_pct=100*amount/principal)


def tests() -> int:
    blank = convert(0, Fraction(0), Fraction(0))
    assert blank == dict(priced_amount=0, priced_cents=None, priced_pct=None)
    assert type(blank['priced_amount']) is Fraction
    zero = convert(2, Fraction(1), Fraction(0))
    assert all(type(x) is Fraction and x == 0 for x in zero.values())
    example = convert(3, Fraction(3, 2), Fraction(999, 100_000))
    assert example == dict(priced_amount=Fraction(1, 100), priced_cents=Fraction(1, 3),
                           priced_pct=Fraction(2, 3))
    count = 3
    # Synthetic full credits verify the same net increment with both fixed
    # fees, even when the additional proceeds are below one microdollar.
    for fixed in (Fraction(0), Fraction(1, 5000)):
        for gap in (Fraction(1, 10_000_000), Fraction(1, 1_000_000), Fraction(1, 3)):
            result = convert(5, Fraction(27, 10), gap)
            delta = result['priced_amount']
            prior = Fraction(5, 2)
            before = prior - prior/1000 - 5*fixed
            after = (prior+delta) - (prior+delta)/1000 - 5*fixed
            assert after-before == gap and delta > gap
            assert result['priced_cents'] * 5 == result['priced_pct'] * Fraction(27, 10) == 100*delta
            count += 1
    for args in ((-1, 1, 0), (True, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0),
                 (1, -1, 0), (1, 1, -1), (1, None, 0), (1, 1, None),
                 (1, 1, True), (1, 1, '0')):
        try:
            convert(*args)
        except ValueError:
            count += 1
        else:
            raise AssertionError('Invalid ledger inputs accepted')
    return count
