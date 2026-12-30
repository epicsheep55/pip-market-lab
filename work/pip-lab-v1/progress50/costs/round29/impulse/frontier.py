"""PIP-334. All inputs are prevalidated integer micro-USDC."""


def frontier(sale, entry, exit_fee, rent):
    """Vary one charge at a time. None means even a zero charge cannot fit."""
    combined_limit = sale - 475_000
    fee_room = combined_limit - entry - exit_fee
    entry_room = 120_000 - entry - rent
    max_entry = min(120_000 - rent, combined_limit - exit_fee)
    max_exit = combined_limit - entry
    max_rent = 120_000 - entry
    return {
        "combined_limit": combined_limit,
        "fee_room": fee_room,
        "entry_room": entry_room,
        "max_entry": max_entry if max_entry >= 0 else None,
        "max_exit": max_exit if max_exit >= 0 and entry_room >= 0 else None,
        "max_rent": max_rent if max_rent >= 0 and fee_room >= 0 else None,
        "required_sale": 475_000 + entry + exit_fee,
    }


def check():
    """Frozen synthetic inputs and expected results, one count per full dictionary."""
    keys = ("combined_limit", "fee_room", "entry_room", "max_entry",
            "max_exit", "max_rent", "required_sale")
    cases = (
        ((474_999, 0, 0, 0), (-1, -1, 120_000, None, None, None, 475_000)),
        ((475_000, 0, 0, 0), (0, 0, 120_000, 0, 0, 120_000, 475_000)),
        ((475_001, 0, 0, 0), (1, 1, 120_000, 1, 1, 120_000, 475_000)),
        # With the opposite fee fixed, the thresholds are 400 on entry and 500 on exit.
        ((475_900, 399, 500, 119_600), (900, 1, 1, 400, 501, 119_601, 475_899)),
        ((475_900, 400, 500, 119_600), (900, 0, 0, 400, 500, 119_600, 475_900)),
        ((475_900, 401, 500, 119_600), (900, -1, -1, 400, None, None, 475_901)),
        ((475_900, 400, 499, 119_600), (900, 1, 0, 400, 500, 119_600, 475_899)),
        ((475_900, 400, 501, 119_600), (900, -1, 0, 399, 500, None, 475_901)),
        ((475_900, 400, 500, 119_599), (900, 0, 1, 400, 500, 119_600, 475_900)),
        ((475_900, 400, 500, 119_601), (900, 0, -1, 399, None, 119_600, 475_900)),
        # Zero is a feasible maximum only if both constraints permit it.
        ((595_000, 120_000, 0, 0), (120_000, 0, 0, 120_000, 0, 0, 595_000)),
        ((595_001, 120_001, 0, 0), (120_001, 0, -1, 120_000, None, None, 595_001)),
        ((475_900, 0, 900, 120_000), (900, 0, 0, 0, 900, 120_000, 475_900)),
        ((475_900, 0, 900, 120_001), (900, 0, -1, None, None, 120_000, 475_900)),
        ((475_900, 0, 901, 0), (900, -1, 120_000, None, 900, None, 475_901)),
        ((475_900, 901, 0, 0), (900, -1, 119_099, 900, None, None, 475_901)),
    )
    for inputs, values in cases:
        expected = dict(zip(keys, values, strict=True))
        result = frontier(*inputs)
        assert result == expected, (inputs, result, expected)
        assert all(value is None or type(value) is int for value in result.values())
    return len(cases)
