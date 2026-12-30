"""Reference arithmetic at $1 per USDC, before rent, with equal gas per leg.

The public snapshots in live33/operator/staged and progress50/steps/screen/before
use the same comparisons in agents/proof.py:89-115 and nominal units in
data/entry_quotes.py:391,424-428. See core/models.py:19 and agents/trade.py:43
for the two illustrative gas amounts. One raw USDC unit is 0.000001 USDC,
worth one microdollar only at par. A bound rate can worsen either side.

The reported 500000 to 499842 endpoints are a numerical illustration.
They supply no intermediate quantity, actual charge, fill or balance.
"""


def amounts(p: int, back: int, g: int) -> dict:
    """p and back are raw USDC principal and minimum return. g is microdollars.

    need95 and restore are minimum *gross* returns in raw USDC. shortfall
    is the nonnegative distance to need95. net is the recovery after both
    assumed charges, and cash_change is the signed change from the start.
    entry includes the first charge once. It is a hypothetical cash debit.
    """
    if any(type(n) is not int for n in (p, back, g)) or p <= 0 or back < 0 or g < 0:
        raise ValueError("Expected positive principal and nonnegative whole return and gas")
    entry = p + g
    proceeds = back - g
    need95 = (95 * p + 99) // 100 + 2 * g
    return {
        "gross_change": back - p,
        "net": proceeds - g,
        "need95": need95,
        "shortfall": max(0, need95 - back),
        "entry": entry,
        "restore": entry + g,
        "cash_change": proceeds - entry,
    }


def tests() -> int:
    """Synthetic boundary checks. No provider request or observation count."""
    count = 0
    for gas, need, restore in ((20_000, 515_000, 540_000), (30_000, 535_000, 560_000)):
        for p, offset in ((499_999, 0), (500_000, 0), (500_001, 1)):
            floor = need + offset
            flat = restore + p - 500_000
            for threshold in (500_000, floor, flat):
                for step in (-1, 0, 1):
                    back = threshold + step
                    row = amounts(p, back, gas)
                    assert all(type(n) is int for n in row.values())
                    assert row["gross_change"] == back - p
                    assert row["net"] == back - 2 * gas
                    assert row["need95"] == floor
                    assert row["shortfall"] == max(0, floor - back)
                    assert (row["shortfall"] == 0) == (100 * row["net"] >= 95 * p)
                    assert row["entry"] == p + gas
                    assert row["restore"] == flat
                    assert row["cash_change"] == row["net"] - p == back - flat
                    count += 1
    for args in ((0, 1, 1), (1, -1, 1), (1, 1, -1), (True, 1, 1), (1, 1.0, 1),
                 (1, 1, None)):
        try:
            amounts(*args)
        except ValueError:
            count += 1
        else:
            raise AssertionError(args)
    return count
