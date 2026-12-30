"""Opening-only lower bound, in whole micro-USDC.

From progress50/costs/round57/Plan.md, at the largest possible mark the
strict opening condition is

  P * (97 * min(U, 1) - 85 * max(U, 1)) > L * (85 * (R + E) + 100 * X).

Here L is microdollars per lamport. The final sale allowance is outside
the 85% haircut. A nonpositive coefficient on P cannot beat nonnegative
charges. Otherwise the least passing integer is floor(rhs/coefficient)+1,
including when the ratio is integral. The principal floor, spending cap,
actual return and other eligibility checks remain separate.
"""
from fractions import Fraction


def minimum(deposit: int, buy_fee: int, sale_fee: int,
            sol: Fraction, usdc: Fraction) -> int:
    """Return the first whole principal clearing the strict best-mark test."""
    if any(type(x) is not int or x < 0 for x in (deposit, buy_fee, sale_fee)):
        raise ValueError("Expected nonnegative integer lamports")
    if any(type(x) is not Fraction or x <= 0 for x in (sol, usdc)):
        raise ValueError("Expected positive exact conversion rates")
    slope = 97 * min(usdc, 1) - 85 * max(usdc, 1)
    if slope <= 0:
        raise ValueError("No principal can clear this strict opening test")
    burden = (85 * (deposit + buy_fee) + 100 * sale_fee) * sol / 1_000
    return burden // slope + 1


def tests() -> int:
    """Check both neighboring principals using forward dollar inequalities."""
    fixture = (
        # At par and one microdollar per lamport, 12 lamports of setup
        # ties at P=85. Moving the same cost to exit ties at P=100.
        (12, 0, 0, Fraction(1000), Fraction(1), 86),
        (0, 12, 0, Fraction(1000), Fraction(1), 86),
        (0, 0, 12, Fraction(1000), Fraction(1), 101),
        (0, 0, 0, Fraction(5), Fraction(1), 1),
        (13, 0, 0, Fraction(1000), Fraction(1), 93),
        (1701, 213, 625, Fraction(1895, 17), Fraction(987, 1000), None),
        (2401, 320, 533, Fraction(7993, 151), Fraction(1007, 1000), None),
        (17, 13, 19, Fraction(1), Fraction(85, 97) + Fraction(1, 10**25), None),
        (11, 19, 7, Fraction(1), Fraction(97, 85) - Fraction(1, 10**25), None),
    )
    for rent, entry, exit_fee, sol, usdc, answer in fixture:
        p = minimum(rent, entry, exit_fee, sol, usdc)
        assert type(p) is int and p > 0
        if answer is not None:
            assert p == answer
        for candidate in (p - 1, p):
            nominal = Fraction(candidate, 1_000_000)
            converted = nominal * usdc
            debit = max(nominal, converted) + Fraction(rent + entry, 10**9) * sol
            mark = min(nominal, converted) * Fraction(97, 100) - Fraction(exit_fee, 10**9) * sol
            margin = mark - Fraction(85, 100) * debit
            assert (margin > 0) == (candidate == p)
            if candidate == p - 1 and answer in (1, 86, 101):
                assert margin == 0

    invalid = (
        (0, 0, 0, Fraction(1), Fraction(85, 97)),
        (0, 0, 0, Fraction(1), Fraction(97, 85)),
        (1, 2, 3, Fraction(2), Fraction(3, 4)),
        (1, 2, 3, Fraction(2), Fraction(5, 4)),
        (None, 0, 0, Fraction(2), Fraction(1)),
        (0, True, 0, Fraction(2), Fraction(1)),
        (0, 0, -1, Fraction(2), Fraction(1)),
        (0, 0, 0, Fraction(0), Fraction(1)),
        (0, 0, 0, Fraction(1), None),
    )
    for args in invalid:
        try:
            minimum(*args)
        except ValueError:
            continue
        raise AssertionError("Accepted impossible or incomplete opening inputs")
    return 2 * len(fixture) + len(invalid)
