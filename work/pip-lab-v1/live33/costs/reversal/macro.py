"""Synthetic sizing only, given a reference profile and a supplied size.watch.

core/models.py:58-60 gives each omitted percentage a default of None.
agents/common.py:34-35 checks exact numeric types and inclusive ranges.
agents/trade.py:25-34,43-48 uses the classification for allocation and gas.
These arithmetic cases cannot identify the source of any input or outcome.
"""


def _screen(watch, btc=None, sol=None, volatility=None, liquidity=100_000):
    # Use percentages as supplied. Zero is a valid observation for all three.
    calm = all(type(x) in (int, float) and low <= x <= high
               for x, low, high in ((btc, -2, 100), (sol, -3, 100), (volatility, 0, 12)))
    plan = watch(828, calm, liquidity, 3)
    return {"entry": plan["entry"], "gas": plan["gas"]}


def example(watch) -> dict:
    """Raw micro-USDC requested and assumed microdollars of gas per leg."""
    return {
        "calm": _screen(watch, 0, 0, 0),
        "omitted_btc": _screen(watch, sol=0, volatility=0),
        "omitted_sol": _screen(watch, btc=0, volatility=0),
        "omitted_volatility": _screen(watch, btc=0, sol=0),
        "present_above_volatility_limit": _screen(watch, 0, 0, 12.01),
        "calm_low_liquidity": _screen(watch, 0, 0, 0, liquidity=49_999),
    }


def tests(watch) -> int:
    from decimal import Decimal
    from math import inf, nan, nextafter

    high = {"entry": 820_000, "gas": 20_000}
    low = {"entry": 500_000, "gas": 30_000}
    small = {"entry": 500_000, "gas": 20_000}
    cases = example(watch)
    assert cases == {
        "calm": high, "omitted_btc": low, "omitted_sol": low,
        "omitted_volatility": low, "present_above_volatility_limit": low,
        "calm_low_liquidity": small,
    }
    count = len(cases)
    for i, (lo, hi) in enumerate(((-2, 100), (-3, 100), (0, 12))):
        values = [0, 0, 0]
        for x in (lo, hi, nextafter(lo, inf), nextafter(hi, -inf)):
            values[i] = x
            assert _screen(watch, *values) == high
            count += 1
        for x in (nextafter(lo, -inf), nextafter(hi, inf), None, True, False,
                  "0", Decimal(0), nan, inf, -inf):
            values[i] = x
            assert _screen(watch, *values) == low
            count += 1
    assert _screen(watch, -2, -3, 0) == high
    assert _screen(watch, 100, 100, 12) == high
    assert _screen(watch, 0, 0, 0, 50_000) == {"entry": 750_000, "gas": 20_000}
    return count + 3
