"""Conditional gross receipts in whole micro-USDC at one fixed principal.

See progress50/costs/round57/{breadth/cash,efficiency/return_floor}.py and
progress50/steps/size/conditional.py lines 66–85. The caller checks size,
available funds and the entry cap independently. No quote or credit is assumed.
"""
from fractions import Fraction
from math import ceil, floor


def cash(p: int, deposit: int, buy_fee: int, sale_fee: int,
         sol: Fraction, usdc: Fraction) -> dict:
    """Deposit is newly paid lamports only. Retain both fees under both outcomes."""
    if any(type(n) is not int or n < 0 for n in (p, deposit, buy_fee, sale_fee)) or not p:
        raise ValueError('Expected positive principal and exact nonnegative whole lamports')
    if any(type(rate) is not Fraction or rate <= 0 for rate in (sol, usdc)):
        raise ValueError('Positive exact conversion rates required')
    unit = sol / 1000
    proceeds = min(Fraction(1), usdc)
    principal = p * max(Fraction(1), usdc)
    entry = principal + (buy_fee + deposit) * unit
    exit_cost = sale_fee * unit

    # Only a fully credited return of this purchase's deposit can remove
    # the locked amount. Cancel it before rounding, never again at sale.
    locked = ceil((entry + exit_cost) / proceeds)
    released = ceil((principal + (buy_fee + sale_fee)*unit) / proceeds)
    need95 = ceil((Fraction(19, 20)*principal + (buy_fee + sale_fee)*unit) / proceeds)
    stop_floor = Fraction(17, 20)*entry + exit_cost
    opening = floor(stop_floor / proceeds) + 1
    best_mark = Fraction(97, 100)*p*proceeds
    required = max(need95, opening) if best_mark > stop_floor else None
    return dict(recover_locked=locked, recover_released=released, need95=need95,
                opening=opening, required=required)


def tests() -> int:
    # Synthetic settings only. No saved price, order or account is needed.
    one = Fraction(1)
    par = Fraction(100)
    simple = cash(425_000, 0, 0, 0, par, one)
    assert simple == dict(recover_locked=425_000, recover_released=425_000,
                          need95=403_750, opening=361_251, required=403_750)
    fees = cash(500_000, 91, 21, 50, Fraction(1000), one)
    assert fees['recover_locked'] == 500_162 and fees['recover_released'] == 500_071
    # A fraction of a microdollar returned need not reduce the integer floor.
    subcent = cash(500_000, 1, 1, 0, Fraction(500), one)
    assert subcent['recover_locked'] == subcent['recover_released'] == 500_001
    below = cash(425_000, 599_999, 0, 0, par, one)
    equal = cash(425_000, 600_000, 0, 0, par, one)
    assert below['required'] == 412_250 and equal['opening'] == 412_251
    assert equal['required'] is None and equal['recover_released'] == 425_000
    count = 5
    # Independently clear denominators and test the first qualifying integer
    # and its predecessor. These checks use the original cash-flow signs.
    for p, r, e, x, s, u in (
        (500_000, 0, 21_000, 50_000, Fraction(123, 2), Fraction(999, 1000)),
        (500_000, 20_003, 21_000, 50_000, Fraction(123, 2), Fraction(1001, 1000)),
        (425_000, 500_000, 0, 0, par, one),
        (425_000, 600_000, 0, 0, par, one),
        (420_019, 400_007, 17, 31, Fraction(111, 2), Fraction(199, 200)),
    ):
        result = cash(p, r, e, x, s, u)
        usd = 1000 * s.denominator
        out = min(u.numerator, u.denominator) * usd
        price = p * max(u.numerator, u.denominator) * usd
        lamport = s.numerator * u.denominator
        paid = price + (e+r)*lamport
        for field, returned in (('recover_locked', 0), ('recover_released', r)):
            b = result[field]
            margin = b*out - x*lamport + returned*lamport - paid
            assert type(b) is int and 0 <= margin < out
            count += 1
        n, k = result['need95'], result['opening']
        assert 0 <= 20*(n*out-(e+x)*lamport)-19*price < 20*out
        assert 0 < 20*(k*out-x*lamport)-17*paid <= 20*out
        count += 2
        def qualifies(b):
            return (20*(b*out-(e+x)*lamport) >= 19*price
                    and min(100*b*out, 97*p*out)-100*x*lamport > 85*paid)
        q = result['required']
        if q is None:
            assert 97*p*out-100*x*lamport <= 85*paid and not qualifies(10**15)
        else:
            assert qualifies(q) and not qualifies(q-1)
        count += 1
    for bad in ((0, 0, 0, 0, par, one), (1, None, 0, 0, par, one),
                (1, -1, 0, 0, par, one), (1, 0, True, 0, par, one),
                (1, 0, 0, None, par, one), (1, 0, 0, 0, Fraction(0), one),
                (1, 0, 0, 0, par, None)):
        try:
            cash(*bad)
        except ValueError:
            count += 1
        else:
            raise AssertionError('Unknown or invalid funding terms accepted')
    return count
