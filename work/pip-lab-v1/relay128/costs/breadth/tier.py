"""PIP-438. Nominal whole-cent plans before conversion, deposits and fees.

Source: progress50/steps/size/conditional.py lines 46-50. The six controls
come from the capital_cents, tier_bps and plan_cents fields of Conditional.json
in the same folder. Each appears four times across the archived setup cases.
This module reads no observations and assigns no purchasable quantity.
"""


def tier(capital_cents: int, bps: int) -> int:
    """Clip the rounded-down percentage to the two archived whole-cent bounds."""
    if type(capital_cents) is not int or capital_cents not in (800, 828):
        raise ValueError("expected the 800 or 828 cent illustration")
    if type(bps) is not int or bps not in (500, 750, 1000):
        raise ValueError("expected 500, 750 or 1000 basis points")
    minimum = (capital_cents + 19) // 20
    maximum = capital_cents // 10
    proposed = capital_cents * bps // 10_000
    return min(maximum, max(minimum, proposed))


def tests() -> int:
    references = (
        (800, 500, 40), (800, 750, 60), (800, 1000, 80),
        (828, 500, 42), (828, 750, 62), (828, 1000, 82),
    )
    for capital, bps, expected in references:
        actual = tier(capital, bps)
        if type(actual) is not int or actual != expected:
            raise AssertionError((capital, bps, expected, actual))

    # Dollar amounts stay in cents. Cross multiplication avoids float rounding.
    challenges = {
        "82 cents exceeds ten percent of 800": 10 * 82 > 800 == 10 * tier(800, 1000),
        "41 cents misses the minimum": 41 * 20 < 828 <= 20 * tier(828, 500),
        "83 cents exceeds the ceiling": 10 * tier(828, 1000) <= 828 < 83 * 10,
        "middle tier floors 62.1 cents": 10 * tier(828, 750) < 621 < 10 * 63,
    }
    for label, valid in challenges.items():
        if not valid:
            raise AssertionError(label)
    malformed = (
        (8, 500), (82, 1000), (801, 750), (800, 0), (828, 751),
        (800, 1025), (800, "750"), ("828", 500), (True, 500), (828, False),
    )
    for capital, bps in malformed:
        try:
            tier(capital, bps)
        except ValueError:
            continue
        raise AssertionError(("unexpected sizing input accepted", capital, bps))
    return len(references) + len(challenges) + len(malformed)
