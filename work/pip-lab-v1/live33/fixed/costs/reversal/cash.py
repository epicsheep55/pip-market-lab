"""Illustrative 620000-microdollar cap, independent of the quoted return.

Charge the entry leg once. A setup deposit remains an unknown debit until
supplied. Passing this single inequality implies no other decision.
"""


def tests(fn) -> int:
    cases = (
        # size, entry gas, USDC rate, setup, pre-setup room, fits
        (500_000, 20_000, "1", None, 100_000, None),
        (500_000, 20_000, "1", 0, 100_000, True),
        (500_000, 20_000, "1", 100_000, 100_000, True),
        (500_000, 20_000, "1", 100_001, 100_000, False),
        (500_000, 30_000, "1", 90_000, 90_000, True),
        (500_000, 30_000, "1", 90_001, 90_000, False),
        (500_000, 20_000, "0.995", 100_001, 100_000, False),
        (500_000, 20_000, "1.005", 97_500, 97_500, True),
        (500_000, 20_000, "1.005", 97_501, 97_500, False),
        # Exact room is 99999.5. Only 99999 whole units fit.
        (500_000, 20_000, "1.000001", 99_999, 99_999, True),
        (500_000, 20_000, "1.000001", 100_000, 99_999, False),
        (750_000, 20_000, "1", None, -150_000, False),
        (750_000, 20_000, "1", 0, -150_000, False),
        (750_000, 20_000, "1.005", None, -153_750, False),
        (820_000, 20_000, "1", None, -220_000, False),
        (820_000, 20_000, "1", 0, -220_000, False),
        (820_000, 20_000, "1.005", None, -224_100, False),
    )
    for size, gas, rate, deposit, room, fits in cases:
        got = fn(size, gas, rate, deposit)
        assert type(got) is tuple and len(got) == 2
        assert type(got[0]) is int and got[0] == room and got[1] is fits
    return len(cases)
