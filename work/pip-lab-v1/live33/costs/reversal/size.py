"""Reference-only watch illustration for three profiles. No application imports.

capital_cents supplies profile limits, not the $10 nominal screening balance.
The caller supplies an explicit calm classification. Zero macro changes can be
calm. An unknown classification cannot be inferred from a false-like value.
Liquidity is in integer USD. Gas is a per-leg screening estimate in microdollars,
never an observed fee. This models no custom charges, deposits or USDC rate,
and cannot establish that a request, quote, approval or purchase took place.
"""


def watch(capital_cents: int, calm: bool, liquidity: int, whales: int) -> dict:
    """Return requested raw USDC, assumed per-leg gas and nominal allocation bps."""
    if type(capital_cents) is not int or capital_cents not in (1000, 800, 828):
        raise ValueError("Expected a supported reference profile in whole cents")
    if type(calm) is not bool:
        raise ValueError("An explicit calm classification is required")
    if not all(type(n) is int and 0 <= n <= 10**20 for n in (liquidity, whales)):
        raise ValueError("Expected known whole-dollar liquidity and a whale count")

    # live/watch.py:80-85 supplies $10 equity and cash. core/limits.py:36-50
    # preserves the profile's rounded 5% minimum and 10% maximum.
    equity = cash = 1_000
    lower, upper = (capital_cents + 19) // 20, capital_cents // 10
    # agents/trade.py:25-47 and core/models.py:19. The nominal tier survives
    # clipping. The gas estimate is separate from the principal requested.
    tier = 500
    if calm and liquidity >= 50_000:
        tier = 750
    if calm and liquidity >= 100_000 and whales >= 3:
        tier = 1_000
    target = max(lower, equity * tier // 10_000)
    cents = min(target, upper, cash, equity // 10)
    return {"entry": cents * 10_000, "gas": 20_000 if calm else 30_000, "tier": tier}


def tests() -> int:
    count = 0
    for capital, high in ((1000, 1_000_000), (800, 800_000), (828, 820_000)):
        for calm, liquidity, whales, tier, entry, gas in (
            (False, 0, 0, 500, 500_000, 30_000),
            (True, 0, 0, 500, 500_000, 20_000),
            (True, 49_999, 3, 500, 500_000, 20_000),
            (False, 50_000, 3, 500, 500_000, 30_000),
            (True, 50_000, 0, 750, 750_000, 20_000),
            (True, 70_000, 5, 750, 750_000, 20_000),
            (True, 99_999, 3, 750, 750_000, 20_000),
            (True, 100_000, 2, 750, 750_000, 20_000),
            (True, 100_000, 3, 1_000, high, 20_000),
            (False, 100_000, 3, 500, 500_000, 30_000),
            (True, 100_001, 4, 1_000, high, 20_000),
            (True, 10**20, 10**20, 1_000, high, 20_000),
        ):
            outcome = watch(capital, calm, liquidity, whales)
            assert outcome == dict(entry=entry, gas=gas, tier=tier)
            assert all(type(v) is int for v in outcome.values())
            count += 1

    for index, bad_values in (
        (0, (None, True, "828", 828.0, 799, 829)),
        (1, (None, 0, 1, "False", "")),
        (2, (None, False, "50000", 50_000.0, -1, 10**20 + 1)),
        (3, (None, True, "3", 3.0, -1, 10**20 + 1)),
    ):
        for value in bad_values:
            data = [828, True, 100_000, 3]
            data[index] = value
            try:
                watch(*data)
            except ValueError:
                count += 1
            else:
                raise AssertionError("Malformed reference input accepted")
    return count
