"""Conditional 75-cent reference arithmetic. No source imports or observations.

Trial02 live/watch.py:80-85 and core/limits.py:13-20 give the disarmed
fixed-profile screening inputs. agents/trade.py:25-48,59-81 defines the
plan. core/models.py:19-21 supplies the estimates. agents/proof.py:89-115
tests the quoted minimum separately. The illustrative 62-cent cap is a
separate constraint. Nothing here establishes a route or a fill.
"""

from fractions import Fraction as F


def _nominal(liquidity, whales, btc=0, sol=0, volatility=0):
    # Artificial fixed profile, in cents, with the reference substitution.
    equity = cash = 1_000
    calm = -2 <= btc <= 100 and -3 <= sol <= 100 and 0 <= volatility <= 12
    tier = 500
    if calm and liquidity >= 50_000:
        tier = 750
    if calm and liquidity >= 100_000 and whales >= 3:
        tier = 1_000
    target = max(50, equity * tier // 10_000)
    return min(target, 100, cash, equity // 10) * 10_000, 20_000 if calm else 30_000


def tests(quote, capacity) -> int:
    liquidity = 50_000
    p, gas = _nominal(liquidity, 3)
    assert (p, gas) == (750_000, 20_000)
    assert _nominal(liquidity - 1, 3) == (500_000, 20_000)
    assert _nominal(liquidity, 3, volatility=13) == (500_000, 30_000)
    assert _nominal(100_000, 3) == (1_000_000, 20_000)

    # First reproduce the plan's five-place slip, then use exact fractions.
    amount = p / 1_000_000
    slip = F(str(round(100 * amount / (liquidity / 2 + amount) + .10, 5)))
    assert slip == F("0.103")
    factor = (1 - F("0.30") / 100) * (1 - slip / 100)
    planned = (p - gas) * factor**2 - gas
    assert planned == F("704132.549083028113")
    assert 100 * (p - planned) / p > 5
    count = 7

    # These thresholds are for a hypothetical minimum at explicit par.
    # Apply only the two network estimates. The plan factor stays separate.
    for boundary in (752_500, 790_000):
        for delta in (-1, 0, 1):
            back = boundary + delta
            row = quote(p, back, gas, "1")
            net = back - 2 * gas
            assert row["fees"] == 40_000 and row["need95"] == 752_500
            assert row["restore"] == 790_000
            assert row["meets"] is (100 * net >= 95 * p)
            assert (back >= row["restore"]) == (net >= p)
            count += 1

    # Principal alone exceeds the cap by 130000, plus one entry charge.
    for setup in (None, 0, 1):
        room, fits = capacity(p, gas, "1", setup)
        assert room == 620_000 - p - gas == -150_000 and fits is False
        count += 1
    return count
