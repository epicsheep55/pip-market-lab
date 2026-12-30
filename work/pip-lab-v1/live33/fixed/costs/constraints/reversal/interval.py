"""Conditional cash restoration only. No deposit return or observed payment.

For a fixed minimum and conversion rates the set of affordable new deposits
is empty or an integer interval beginning at zero. If even zero fees cannot
restore cash, adding costs cannot help. At two fee ceilings a pass covers
lower charges for that deposit only. To cover every unknown deposit through
5000000 lamports the ceiling interval must extend all the way to 5000000.
The middle scenario reserves 50000 on sale even with a one-lamport buy.
"""


def tests(fn) -> int:
    # Gross differs by one at each side of four independent boundaries.
    # Values are the largest new deposit in lamports for each charge case.
    cases = (
        (502_512, (None, None, None)),
        (502_513, (7, None, None)),
        (505_527, (49_989, None, None)),
        (505_528, (50_006, 5, None)),
        (508_542, (99_988, 49_987, None)),
        (508_543, (100_004, 50_003, 4)),
        (810_050, (5_000_000, 5_000_000, 4_999_995)),
        (810_051, (5_000_000, 5_000_000, 5_000_000)),
    )
    charges = (("zero", 0), ("best_policy", 50_001), ("ceiling", 100_000))
    count = 0
    for back, bounds in cases:
        row = fn("60", "0.995", back, 500_000)
        for (label, fees), limit in zip(charges, bounds, strict=True):
            got = row[label]["cash_max"]
            # Check both endpoints by multiplying through in thousandths
            # of a microdollar, independently of a floor or search routine.
            slack = 995 * back - 500_000_000 - 60 * fees
            if limit is None:
                assert got is None and slack < 0
            else:
                assert type(got) is int and got == limit
                assert 60 * got <= slack
                assert got == 5_000_000 or 60 * (got + 1) > slack
        count += 1

    # At a premium, principal increases and credit stays capped at par.
    # Exact equality allows zero setup. The next representable decimal
    # SOL price removes that last option despite an unchanged integer gross.
    for sol, back, expected in (
        ("60", 508_499, None),
        ("60", 508_500, 0),
        ("60.00000000000001", 508_500, None),
        ("60.00000000000001", 508_501, 16),
    ):
        actual = fn(sol, "1.005", back, 500_000)["ceiling"]["cash_max"]
        assert type(actual) is type(expected) and actual == expected
        count += 1
    return count
