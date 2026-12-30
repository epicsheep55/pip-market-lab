"""Attack the distinction between a favorable fee comparison and a valid pair."""

from fractions import Fraction


def tests(paired, examples) -> int:
    rows = examples() if callable(examples) else examples
    base = rows["favorable_build"].copy()
    if base != dict(size=500000, bps=75, buy_out=515000, buy_min=511138,
                    sell_in=511138, sell_out=518891, sell_min=515000):
        raise AssertionError("favorable fixture changed")
    calls = 0

    def case(expected, row=base, gas=20000, rate="1", review="1", spot=1):
        nonlocal calls
        calls += 1
        try:
            result = paired(row.copy(), gas, rate, review, spot)
        except ValueError:
            if expected is None:
                return
            raise
        if expected is None:
            raise AssertionError(("accepted invalid monetary pair", calls))
        need, restore, meets = expected
        want = dict(need95=need, restore=restore, meets=meets, fees=2*gas)
        if result != want or any(type(result[k]) is not type(v) for k, v in want.items()):
            raise AssertionError((calls, want, result))

    # Only the guaranteed minimum goes into the fee test. Keep the market
    # bands unchanged by scaling the common spot along with the USDC rate.
    case((515000, 540000, True))
    case((515000, 540000, False), dict(base, sell_out=518890, sell_min=514999))
    case((535000, 560000, False), gas=30000)
    case((517375, 542500, False), rate="1.005", review="1.005", spot=Fraction(201, 200))
    case((517588, 542714, False), rate="0.995", review="0.995", spot=Fraction(199, 200))
    case((752500, 790000, True), dict(size=750000, bps=75, buy_out=1, buy_min=1,
                                     sell_in=1, sell_out=795675, sell_min=789708), spot=772500)

    # At 511138 units, floor(1.03 * units) = 526472. The next quoted
    # micro still beats 95%, with internally consistent 75 bp minima.
    case((515000, 540000, True), dict(base, sell_out=526472, sell_min=522524))
    case(None, dict(base, sell_out=526473, sell_min=522525))
    case(None, dict(base, buy_out=515001, buy_min=511139, sell_in=511139))
    case(None, dict(base, sell_in=515000))
    case(None, dict(base, buy_min=511137, sell_in=511137))
    case(None, dict(base, sell_min=515001))
    case(None, dict(base, size=820000))
    case(None, rows["flat_order"])
    case(None, rate=None, review=None)
    case(None, rate=None)
    case(None, review=None)
    case(None, review="1.00000000000001")
    case(None, rate="0.995", review="0.995")  # unchanged spot breaches buy upper
    return calls
