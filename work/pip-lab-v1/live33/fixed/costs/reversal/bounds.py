"""Rate sensitivity of one invented 50-cent reverse minimum.

Assume all non-rate pricing inputs independently valid. A changed or
missing bound rate clears the preview on recheck under trial02
data/entry_quotes.py:357-370. A generic unbound quote's par convention
in agents/proof.py:89-100 cannot rescue either preview case.
"""

from decimal import Decimal as D


def tests(compare) -> int:
    def cost(rate, minimum=515_000):
        return compare(500_000, 10_000, True, minimum, rate)

    par = cost(D(1))
    assert par["quote_ok"] and par["quoted"] == par["threshold"] == 475_000
    assert not cost(D(1), 514_999)["quote_ok"]
    count = 2
    for rate, net, threshold, first in (
        (D(".995"), 472_425, 475_000, 517_588),
        (D("1.005"), 475_000, 477_375, 517_375),
    ):
        row = cost(rate)
        assert (row["quoted"], row["threshold"]) == (net, threshold)
        assert not row["quote_ok"] and row["planned"] == par["planned"]
        assert not cost(rate, first - 1)["quote_ok"]
        assert cost(rate, first)["quote_ok"]
        count += 3

    # Passing at an explicit rate of 1 does not supply a missing rate.
    try:
        cost(None)
    except ValueError:
        count += 1
    else:
        raise AssertionError("Missing preview rate silently became par")
    return count
