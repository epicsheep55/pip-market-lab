"""Invented net values only. No price, token quantity, charge or fill.

Grant a stronger rule than the observer provides. Suppose the warning
perfectly indicates failure of the par 95% check for this exact 50-cent
case. Even then it cannot identify the net value or demonstrate profit.
"""


def example() -> tuple[dict, ...]:
    principal = 500_000
    return tuple({
        "pair_50": 1,
        "hypothetical_net_before_rent": net,
        "ideal_warning": 100 * net < 95 * principal,
        "difference_from_principal": net - principal,
    } for net in (474_998, 474_999, 475_000, 499_999, 500_001))


def tests() -> int:
    a, b, equal, lower, higher = example()
    assert all(x["pair_50"] == 1 for x in (a, b, equal, lower, higher))
    assert a["ideal_warning"] and b["ideal_warning"]
    assert a["hypothetical_net_before_rent"] != b["hypothetical_net_before_rent"]
    assert not equal["ideal_warning"] and equal["difference_from_principal"] == -25_000
    assert not lower["ideal_warning"] and not higher["ideal_warning"]
    assert (lower["difference_from_principal"], higher["difference_from_principal"]) == (-1, 1)
    return 6
