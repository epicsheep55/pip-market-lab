"""Necessary gross cash bound at par, using one common mark and 75 bp.

Value of the guaranteed buy lot cannot exceed 103% of principal. Its
quoted sale cannot exceed 103% of that value. Favorably ignore any buy
haircut, then apply the sale haircut to the largest integer quote. This
bound does not establish lot attainability, admission or a feasible route.
New rent stays locked. Each leg uses the 50000-lamport fee ceiling.
"""

from fractions import Fraction


def tests(fn) -> int:
    # Principal, incremental deposit, gross minimum bound, exact crossing
    # in USD/SOL and last whole cent that can still cover the outlay.
    rows = (
        (400_000, 754_475, 421_178, "847120/34179", 2_478),
        (600_000, 754_475, 631_766, "1270640/34179", 3_717),
        (800_000, 754_475, 842_355, "1694200/34179", 4_956),
        (400_000, 0, 421_178, "10589/50", 21_178),
        (600_000, 0, 631_766, "15883/50", 31_766),
        (800_000, 0, 842_355, "8471/20", 42_355),
    )
    for p, rent, upper, crossing, cents in rows:
        result = fn(p, rent)
        assert type(result) is dict and set(result) == {"upper", "max_sol"}
        assert type(result["upper"]) is int and result["upper"] == upper
        assert type(result["max_sol"]) is str and result["max_sol"] == crossing

        # ceil(397 * q / 400) == q - floor(3 * q / 400).
        q = p * 103**2 // 100**2
        assert q - 3 * q // 400 == upper
        locked_and_fees = rent + 2 * 50_000
        assert Fraction((upper - p) * 1_000, locked_and_fees) == Fraction(crossing)
        room = (upper - p) * 100_000
        assert cents * locked_and_fees <= room < (cents + 1) * locked_and_fees
        assert (cents * locked_and_fees == room) is (rent == 0)
    return len(rows)
