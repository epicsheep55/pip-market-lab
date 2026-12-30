"""Strict best-case opening mark at 500,000 micro-USDC and parity.

Static reference: work/pip-lab-v1/entry_clock/boundary3/scratch/live/admission.py
SHA-256 c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea
check_debit compares net_exit > 0.85 * cost. The guaranteed purchase mark
is assumed nonbinding. The sale allowance is 50,000 lamports. There is no
rent refund. This isolates one necessary condition, with no eligibility claim.

slack is micro-USD: positive clears, zero fails, negative fails. At price p
USD/SOL, each lamport costs p/1000 micro-USD. Zero price is a mathematical
reference only. No price bands or separate fee, reserve or sizing tests apply.
"""
from decimal import Decimal
from fractions import Fraction


def _line(sale, rent, entry):
    if any(type(n) is not int or n < 0 for n in (sale, rent, entry)):
        raise ValueError("sale, rent and entry must be nonnegative integers")
    mark = min(sale, 485000)  # 97% of principal
    intercept = mark - 425000  # 85% of principal
    slope = Fraction(20 * 50000 + 17 * (rent + entry), 20000)
    return intercept, slope


def limit(sale, rent, entry):
    """Exclusive upper price in USD/SOL, or None if zero cannot clear."""
    intercept, slope = _line(sale, rent, entry)
    return intercept / slope if intercept > 0 else None


def slack(price, sale, rent, entry):
    """Exact signed micro-USD above the strict opening stop."""
    if type(price) not in (int, Fraction, Decimal, float):
        raise ValueError("price must be a nonnegative number")
    p = Fraction(str(price)) if type(price) is float else Fraction(price)
    if p < 0:
        raise ValueError("negative price")
    intercept, slope = _line(sale, rent, entry)
    return intercept - p * slope


def check():
    """Synthetic threshold identities, without a price sweep or live inputs."""
    step = Fraction(1, 1000000)
    # With 20,000 combined lamports each USD/SOL consumes 50 + 17 micro-USD.
    cases = (
        ((428000, 3000, 17000), Fraction(3000, 67)),
        ((485000, 19000, 1000), Fraction(60000, 67)),
        ((490000, 7000, 13000), Fraction(60000, 67)),
    )
    checks = []
    for terms, expected in cases:
        edge = limit(*terms)
        checks.extend((
            type(edge) is Fraction and edge == expected,
            slack(edge, *terms) == 0 and not (slack(edge, *terms) > 0),
            slack(edge - step, *terms) == 67 * step > 0,
            slack(edge + step, *terms) == -67 * step < 0,
        ))
    checks.extend((
        limit(425000, 0, 1000) is None and slack(0, 425000, 0, 1000) == 0,
        limit(424999, 0, 1000) is None and slack(0, 424999, 0, 1000) == -1,
        limit(425001, 0, 1000) == Fraction(20, 1017),
    ))
    for index, passed in enumerate(checks, 1):
        if not passed:
            raise AssertionError(("strict opening mark", index))
    return len(checks)
