"""PIP-438 fixed-cap arithmetic and the archived $8 conditional size policy.

References in work/pip-lab-v1: progress50/steps/size/conditional.py (ticket)
and progress50/costs/round32/independent.py (size_account). No I/O or quotes.
Amounts are whole micro-USDC, charges and deposit reservations are lamports.
"""
from fractions import Fraction


def _rates(sol, usdc):
    if any(type(v) not in (int, Fraction) or v <= 0 for v in (sol, usdc)):
        raise ValueError("positive exact rates required")
    return Fraction(sol), Fraction(usdc)


def principal(cap_cents: int, deposit: int, fee: int,
              sol: Fraction, usdc: Fraction) -> int:
    """Theoretical ceiling from the supplied costs only, zero if no unit fits.

    This ceiling does not impose a nominal tier or a minimum principal. Calling
    it with a previously paid bridge excluded is a current-debit comparison.
    """
    if any(type(n) is not int or n < 0 for n in (cap_cents, deposit, fee)):
        raise ValueError("nonnegative whole cap and lamport amounts required")
    sol, usdc = _rates(sol, usdc)
    debit_rate = max(Fraction(1), usdc)
    available = 10000 * cap_cents - (deposit + fee) * sol / 1000
    amount = max(0, available // debit_rate)
    if available >= 0:
        assert amount * debit_rate <= available < (amount + 1) * debit_rate
    return amount


def sized(plan_cents: int, both_deposits: int,
          sol: Fraction, usdc: Fraction) -> int | None:
    """Archived $8 policy. Return None if the initial reserve blocks the floor.

    Pass the sum of destination and bridge minima even for a reusable bridge.
    Measuring a smaller reservation requires at least one raw unit of clipping.
    The full 50,000-lamport fee is reserved regardless of a lower eventual fee.
    """
    if type(plan_cents) is not int or not 40 <= plan_cents <= 80:
        raise ValueError("expected a cent proposal in the $8 bracket")
    if type(both_deposits) is not int or not 0 < both_deposits <= 5000000:
        raise ValueError("unknown or unsupported two-account reservation")
    sol, usdc = _rates(sol, usdc)
    if not Fraction(1, 100) <= sol <= 100000 or not Fraction(995, 1000) <= usdc <= Fraction(1005, 1000):
        return None
    # The $8 profile has a 40-cent minimum and an 80-cent all-in maximum.
    low_rate = min(Fraction(1), usdc)
    minimum = -(-400000 // low_rate)
    target = 10000 * plan_cents
    nominal = target // usdc
    assert (minimum - 1) * low_rate < 400000 <= minimum * low_rate
    assert nominal * usdc <= target < (nominal + 1) * usdc
    broad = principal(80, 5000000, 50000, sol, usdc)
    if broad < minimum:
        return None
    desired = max(nominal, minimum)
    initial = min(broad, desired)
    measure = initial < nominal
    assert measure == ((initial + 1) * usdc <= target)
    reserve = both_deposits if measure else 5000000
    ceiling = principal(80, reserve, 50000, sol, usdc)
    result = min(ceiling, desired)
    assert minimum <= result <= desired
    assert result * max(1, usdc) + (reserve + 50000) * sol / 1000 <= 800000
    assert result + 1 > desired or result + 1 > ceiling
    return result


def tests() -> int:
    # Synthetic rates and reservations. No archived case loaded or repriced.
    par = Fraction(1)
    sol = Fraction(50)
    both = 1500000
    assert principal(80, both, 50000, sol, par) == 722500
    assert principal(80, both + 1, 50000, sol, par) == 722499
    assert principal(80, both - 1, 50000, sol, par) == 722500
    assert principal(80, 0, 0, sol, Fraction(1001, 1000)) == 799200
    assert principal(80, 0, 0, sol, Fraction(999, 1000)) == 800000
    assert principal(80, 16000001, 0, sol, par) == 0
    assert sized(40, both, sol, par) == 400000
    assert sized(60, both, sol, par) == 600000
    assert sized(80, both, sol, par) == 722500
    assert sized(40, both, sol, Fraction(999, 1000)) == 400401
    assert sized(40, both, sol, Fraction(1001, 1000)) == 400000
    assert sized(80, both, sol, par) < principal(80, both, 21000, sol, par)
    assert sized(80, both, sol, par) < principal(80, both // 2, 50000, sol, par)
    # One microdollar beyond the preliminary reserve cannot invoke measurement.
    edge = Fraction(400000 * 1000, 5050000)
    step = Fraction(1000, 5050000)
    assert sized(40, both, edge, par) == 400000
    assert sized(40, both, edge + step, par) is None
    assert sized(40, both, edge - step, par) == 400000
    assert sized(80, both, sol, Fraction(1006, 1000)) is None
    assert sized(80, both, sol, Fraction(994, 1000)) is None
    bad = [(81, both, sol, par), (40, None, sol, par), (60, 0, sol, par),
           (80, both, None, par), (80, both, sol, False)]
    for case in bad:
        try:
            sized(*case)
        except ValueError:
            continue
        raise AssertionError("unsupported sizing argument accepted")
    return 18 + len(bad)
