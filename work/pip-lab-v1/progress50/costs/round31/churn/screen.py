"""Exact arithmetic for the funded scanner's 95% test alone at USDC parity.

Synthetic inputs only. SOL prices are dollars, sale and gas are micro-dollars.
This models the rounding branch for all nonnegative rational inputs. Separate
price validity, gas validity, setup, routing and admission checks are excluded.

The archived entry_clock/boundary3/scratch and installed outputs/crypto_consensus
sources matched. SHA-256 for files and excerpts (UTF-8 lines joined by LF,
without a trailing newline on the excerpts):
agents/trade.py   c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e
         44-47    c96a41e18212f41a7b5119d1ac88a850d7b6779af4d100bdb8cca5fb7dd1e300
agents/proof.py   74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b
         94-115   998b5ab9cb83849babf18ab0e48895356e38895aca9500d660818deacf1e15e5
"""
from fractions import Fraction


def gas(price):
    """Round 50,000 lamports per leg up to a multiple of 100 micro-dollars."""
    if type(price) not in (Fraction, int) or price < 0:
        raise ValueError("expected a nonnegative exact SOL price")
    # Exact fee = 50 * price. Round each leg before summing.
    return 100 * (-(-price // 2))


def limit(sale):
    """Highest inclusive price with sale - 2 * gas(price) >= 95% of 500,000."""
    if type(sale) not in (Fraction, int):
        raise ValueError("expected sale in exact micro-dollars")
    if sale < 475_000:
        return None
    steps = (sale - 475_000) // 200
    return Fraction(2 * steps)


def check():
    """Synthetic boundary fixtures. Price zero is a mathematical endpoint."""
    epsilon = Fraction(1, 10_000)
    count = 0
    for price, expected in (
        (0, 0), (epsilon, 100), (2, 100), (2 + epsilon, 200),
        (45, 2300), (60 - epsilon, 3000), (60, 3000),
        (60 + epsilon, 3100), (75, 3800),
    ):
        result = gas(Fraction(price))
        if type(result) is not int or result != expected:
            raise AssertionError(("leg", price, expected, result))
        count += 1
    for sale, expected in (
        (474_999, None), (475_000, 0), (475_199, 0), (Fraction(950_399, 2), 0),
        (475_200, 2), (479_500, 44), (479_600, 46), (481_000, 60),
        (482_600, 76), (500_000, 250),
    ):
        result = limit(sale)
        if expected is None:
            if result is not None or sale - 2 * gas(Fraction(0)) >= 475_000:
                raise AssertionError(("impossible", sale, result))
        elif (type(result) is not Fraction or result != expected
              or sale - 2 * gas(result) < 475_000
              or sale - 2 * gas(result + epsilon) >= 475_000):
            raise AssertionError(("limit", sale, expected, result))
        count += 1
    return count
