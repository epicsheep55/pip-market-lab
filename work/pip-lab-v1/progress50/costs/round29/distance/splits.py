"""Illustrative charge limits in integer micro-USDC. No fee changes assumed."""


def check():
    """Fixed examples. Each tuple gives the sale, rent, and four expected limits."""
    # sale, rent, equal per leg, combined, maximum entry share, minimum exit share
    fixtures = (
        (474_999,       0,    None,    None,    None,    None),
        (475_000,       0,       0,       0,       0,       0),
        (475_000, 120_000,       0,       0,       0,       0),
        (475_001,       0,       0,       1,       1,       0),
        (500_001,       0,  12_500,  25_001,  25_001,       0),
        (500_001, 107_500,  12_500,  25_001,  12_500,  12_501),
        (500_001, 119_999,       1,  25_001,       1,  25_000),
        (500_001, 120_000,       0,  25_001,       0,  25_001),
        (500_001, 120_001,    None,    None,    None,    None),
        (500_000, 107_500,  12_500,  25_000,  12_500,  12_500),
        (715_000,       0, 120_000, 240_000, 120_000, 120_000),
        (715_001,       0, 120_000, 240_001, 120_000, 120_001),
    )
    keys = ("equal_limit", "combined_max", "entry_share_max", "exit_share_min")
    for sale, rent, *limits in fixtures:
        actual = split(sale, rent)
        expected = dict(zip(keys, limits, strict=True))
        if actual != expected or any(type(actual[k]) is not type(expected[k]) for k in keys):
            raise AssertionError((sale, rent, actual, expected))
    return len(fixtures)


def split(sale, rent):
    """For validated amounts, bound equal charges and shares at the combined limit."""
    total = sale - 475_000
    entry_room = 120_000 - rent
    if total < 0 or entry_room < 0:
        return dict(equal_limit=None, combined_max=None,
                    entry_share_max=None, exit_share_min=None)
    entry = min(total, entry_room)
    return dict(equal_limit=min(total // 2, entry_room), combined_max=total,
                entry_share_max=entry, exit_share_min=total - entry)
