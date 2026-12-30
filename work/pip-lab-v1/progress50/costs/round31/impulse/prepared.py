"""Exact 95% recovery for 500,000 micro-USDC at par, synthetic arithmetic only.

The archived buy check charges the prepared entry fee plus 50,000 lamports
for exit. A lower exit argument represents a separate fee sensitivity only.
This module isolates the recovery inequality from every other entry check.

Static references under work/pip-lab-v1/entry_clock/boundary3/scratch/live/
admission.py lines 25, 163-169, 345, 365, 383-394
SHA256 c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea
preflight.py lines 30-32, 313
SHA256 378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7
"""
from fractions import Fraction


def _lamports(entry, exit_fee):
    if any(type(n) is not int or n < 0 for n in (entry, exit_fee)):
        raise ValueError("Fees must be nonnegative whole lamports")
    if entry + exit_fee == 0:
        raise ValueError("A positive combined fee is required for a finite price limit")
    return entry + exit_fee


def limit(sale, entry, exit_fee):
    """Largest inclusive USD/SOL price for a given gross resale in micro-USDC."""
    if type(sale) is not int or sale < 0:
        raise ValueError("Resale must be a nonnegative integer in micro-USDC")
    fees = _lamports(entry, exit_fee)
    if sale <= 475_000:
        return None
    return Fraction((sale - 475_000) * 1_000, fees)


def required(price, entry, exit_fee):
    """Minimum whole micro-USDC resale, rounding combined fees up only once."""
    if not isinstance(price, Fraction) or price <= 0:
        raise ValueError("A positive Fraction in USD per SOL is required")
    numerator = _lamports(entry, exit_fee) * price.numerator
    denominator = 1_000 * price.denominator
    return 475_000 + (numerator + denominator - 1) // denominator


def check():
    """Frozen cases. A 21,000-lamport entry is illustrative, never an observed fee."""
    resale_cases = (
        (Fraction(60), 21_000, 50_000, 479_260),
        (Fraction(59_999, 1_000), 21_000, 50_000, 479_260),
        (Fraction(60_001, 1_000), 21_000, 50_000, 479_261),
        (Fraction(60), 50_000, 50_000, 481_000),
        (Fraction(60), 21_000, 21_000, 477_520),
        (Fraction(60), 50_000, 21_000, 479_260),
        (Fraction(1, 3), 21_000, 50_000, 475_024),
        (Fraction(60), 21_001, 20_999, 477_520),
    )
    limit_cases = (
        (474_999, 21_000, 50_000, None),
        (475_000, 21_000, 50_000, None),
        (475_001, 21_000, 50_000, Fraction(1, 71)),
        (479_259, 21_000, 50_000, Fraction(4_259, 71)),
        (479_260, 21_000, 50_000, Fraction(60)),
        (479_260, 50_000, 50_000, Fraction(213, 5)),
        (477_520, 21_000, 21_000, Fraction(60)),
    )
    for price, entry, exit_fee, sale in resale_cases:
        result = required(price, entry, exit_fee)
        assert type(result) is int and result == sale
        assert limit(sale - 1, entry, exit_fee) < price <= limit(sale, entry, exit_fee)
    for sale, entry, exit_fee, expected in limit_cases:
        threshold = limit(sale, entry, exit_fee)
        if expected is None:
            assert threshold is None
        else:
            assert type(threshold) is Fraction and threshold == expected
            assert required(threshold, entry, exit_fee) == sale
            assert required(threshold + Fraction(1, 1_000_000), entry, exit_fee) > sale
    return len(resale_cases) + len(limit_cases)
