"""At par, in whole micro-USDC. No refund or extra charge is assumed."""


def calc(principal, back, buy, sell, held):
    if any(type(x) is not int or x < 0 for x in (principal, back, buy, sell, held)):
        raise ValueError("amounts must be nonnegative integers")
    if principal == 0:
        raise ValueError("principal must be positive")
    # The 95% test includes both fees but no deposit. Round once, upward.
    minimum = (19 * principal + 19) // 20
    need95 = minimum + buy + sell
    debit = principal + buy + held
    recover = debit + sell
    return dict(need95=need95, delta95=back - need95, debit=debit,
                recover=recover, cash_delta=back - recover,
                fee_loss=principal + buy + sell - back,
                cap_ok=debit <= 620000,
                equal_cap=None if back < minimum else (back - minimum) // 2)


def tests():
    on_edge = calc(500000, 500000, 12500, 12500, 107500)
    assert on_edge == dict(need95=500000, delta95=0, debit=620000, recover=632500,
                           cash_delta=-132500, fee_loss=25000, cap_ok=True, equal_cap=12500)
    over = calc(500000, 500000, 12500, 12500, 107501)
    assert not over["cap_ok"] and over["cash_delta"] == -132501
    assert all(over[k] == on_edge[k] for k in ("need95", "delta95", "fee_loss", "equal_cap"))
    odd = calc(101, 102, 2, 3, 0)
    assert odd["need95"] == 101 and odd["delta95"] == 1 and odd["equal_cap"] == 3
    assert calc(101, 103, 3, 3, 0)["equal_cap"] == 3
    assert calc(101, 103, 4, 4, 0)["delta95"] == -1
    assert calc(101, 95, 0, 0, 0)["equal_cap"] is None
    assert calc(101, 96, 0, 0, 0)["equal_cap"] == 0
    restored = calc(1000, 1020, 2, 7, 11)
    assert restored["cash_delta"] == 0 and restored["fee_loss"] == -11
    assert calc(1, 0, 0, 0, 0)["delta95"] == -1
    cases = [(0, 1, 0, 0, 0), (2, -1, 0, 0, 0), (2, 2, True, 0, 0),
             (2, 2, 0, 1.0, 0), (2, 2, 0, 0, None)]
    for case in cases:
        try:
            calc(*case)
        except ValueError:
            continue
        raise AssertionError(("invalid amount accepted", case))
    return 10 + len(cases)
