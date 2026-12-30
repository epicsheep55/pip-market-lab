"""Synthetic trial02 arithmetic before rent. No vote or route is validated.

All quantities except the plan slippage percentage and USDC rate use
millionths at par. Supplied rates must be explicit for the preview examples.
"""

from decimal import Decimal as D, localcontext


def compare(principal: int, liquidity: int, calm: bool, minimum: int, rate: D) -> dict:
    """Compare a valid reference plan to a hypothetical reverse minimum."""
    if (type(principal) is not int or principal not in (500_000, 820_000)
            or type(liquidity) is not int or not 1 <= liquidity <= 10**20
            or type(calm) is not bool or principal == 820_000 and not calm
            or type(minimum) is not int or not 0 < minimum < 2**64
            or type(rate) is not D or not rate.is_finite() or not D(".995") <= rate <= D("1.005")):
        raise ValueError("Expected a supported synthetic comparison with an explicit rate")
    gas = 20_000 if calm else 30_000
    # agents/trade.py:35-43 rounds the floating plan slip first.
    amount = principal / 1_000_000
    slip = D(str(round(100 * amount / (liquidity / 2 + amount) + .10, 5)))
    if not 0 <= slip <= 1:
        raise ValueError("Outside the valid plan slip range")
    with localcontext(prec=60):
        factor = D(".997") * (1 - slip / 100)
        planned = (principal - gas) * factor**2 - gas
        gap = 100 * (principal - planned) / principal
    # agents/proof.py:89-115 uses the supplied minimum without reapplying
    # the planner's factor. The two calculations never feed each other.
    with localcontext(prec=96):
        quoted = minimum * min(D(1), rate) - 2 * gas
        threshold = D(".95") * (principal * max(D(1), rate))
    return dict(gas=gas, slip=slip, planned=planned, gap=gap, plan_ok=0 <= gap <= 5,
                quoted=quoted, threshold=threshold, quote_ok=quoted >= threshold)


def tests() -> int:
    count = 0
    for p, liquidity, calm, at, slip, planned in (
        (500_000, 10_000, True, 515_000, ".11", "456075.2238164272"),
        (500_000, 10_000, False, 535_000, ".11", "436156.9899869183"),
        (820_000, 100_000, True, 819_000, ".10164", "773591.524307715088512"),
    ):
        for offset in (-1, 0, 1):
            row = compare(p, liquidity, calm, at + offset, D(1))
            assert row["slip"] == D(slip) and row["planned"] == D(planned)
            assert not row["plan_ok"] and row["gap"] > 5
            assert row["quoted"] == row["threshold"] + offset
            assert row["quote_ok"] is (offset >= 0)
            count += 1
    return count
