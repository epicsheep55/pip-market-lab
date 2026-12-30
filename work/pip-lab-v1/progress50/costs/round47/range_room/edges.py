"""Synthetic challenges for the fixed-ledger break-even calculation.

Rows are (principal, gross movement, net result, fee, adverse and tick effects)
in integer millionths of a dollar. The net is independently supplied.
"""
from fractions import Fraction as Q


_UNEVEN = ((420_000, -2_940, -4_200, 840, 420),
           (600_000, 1_800, 0, 1_200, 600))
_REUSED = ((500_000, 500, -1_000, 1_000, 500),) * 18
_COMMISSION = ((500_000, 401, -999, 1_000, 400),)


def _inputs(rows):
    return (len(rows), *(Q(sum(row[i] for row in rows), 1_000_000) for i in range(5)))


def _expected(rows):
    sales, principal, gross, net, fees, drag = _inputs(rows)
    # Recover total friction and the signed gap from the independent net,
    # rather than recomputing net from the expense components.
    expense = gross - net
    assert expense == fees + drag
    need = -min(Q(0), net)
    priced = need + need / 999
    result = dict(expense=expense, deficit=-min(Q(0), gross), gap=-net,
                  needed=need, priced_amount=priced, exceeds=need > expense)
    for key, amount in (("fee_pct", fees), ("drag_pct", drag),
                        ("hurdle_pct", expense), ("gross_pct", gross),
                        ("uplift_pct", need), ("priced_pct", priced)):
        result[key] = amount / (principal / 100) if sales else None
    result["cents"] = need / sales * 100 if sales else None
    result["priced_cents"] = priced / sales * 100 if sales else None
    return result


def tests():
    """Check the synthetic examples and distinguish wrong denominators."""
    mixed = _expected(_UNEVEN)
    repeated = _expected(_REUSED)
    sale = _expected(_COMMISSION)
    checks = (
        mixed["uplift_pct"] == Q(7, 17),
        mixed["uplift_pct"] != Q(1, 2),  # unweighted mean of 1% and 0%
        mixed["cents"] == Q(21, 100),
        mixed["gross_pct"] == -Q(19, 170),
        mixed["hurdle_pct"] == Q(3, 10),
        mixed["deficit"] == Q(114, 100_000),
        mixed["exceeds"] is True,
        _inputs(_REUSED)[1] == 9,  # 18 uses of 50 cents
        repeated["uplift_pct"] == Q(1, 5),
        repeated["uplift_pct"] != repeated["needed"] * 100 / 8,
        repeated["uplift_pct"] != repeated["needed"] * 100 / Q(1, 2),
        sale["priced_amount"] == Q(1, 1_000),
        sale["priced_amount"] * Q(999, 1_000) == sale["needed"],
        sale["priced_amount"] * Q(999, 1_000)**2 < sale["needed"],
        _expected(())["cents"] is None,
    )
    for index, ok in enumerate(checks):
        if not ok:
            raise AssertionError(("synthetic fixture", index))
    return len(checks)


def challenge(measure):
    """Probe the integrated calculation without consulting any study rows."""
    portfolios = [
        ("no sales", ()), ("unequal principals", _UNEVEN),
        ("turnover above initial cash", _REUSED),
        ("one incremental commission", _COMMISSION),
        ("zero costs, zero net", ((500_000, 0, 0, 0, 0),)),
        ("offsetting sales", ((420_000, 4_000, 3_000, 800, 200),
                              (600_000, -1_500, -3_000, 1_000, 500))),
    ]
    # One millionth on either side of gross zero and net zero.
    for gross in (-1, 0, 1, 1_499, 1_500, 1_501):
        portfolios.append((f"gross {gross}", ((500_000, gross, gross - 1_500, 1_000, 500),)))
    for name, rows in portfolios:
        result = measure(*_inputs(rows))
        for key, expected in _expected(rows).items():
            if key not in result or type(result[key]) is not type(expected) or result[key] != expected:
                raise AssertionError((name, key, expected, result.get(key)))

    valid = list(_inputs(_COMMISSION))
    invalid = (
        ("negative count", 0, -1), ("boolean count", 0, True),
        ("fractional count", 0, Q(1, 2)), ("no sales with amounts", 0, 0),
        ("zero principal", 1, Q(0)), ("negative principal", 1, Q(-1)),
        ("missing principal", 1, None), ("missing gross", 2, None),
        ("missing net", 3, None), ("missing fee", 4, None), ("missing drag", 5, None),
        ("one-unit mismatch", 3, valid[3] + Q(1, 1_000_000)),
    )
    bad = []
    for name, slot, value in invalid:
        args = valid.copy()
        args[slot] = value
        bad.append((name, args))
    # Preserve the identity in both cases to isolate negative cost rejection.
    bad.extend((
        ("negative fee", _inputs(((500_000, 401, -999, -1, 1_401),))),
        ("negative drag", _inputs(((500_000, 401, -999, 1_401, -1),))),
    ))
    for name, args in bad:
        try:
            measure(*args)
        except ValueError:
            continue
        raise AssertionError(("invalid portfolio accepted", name))
    return len(portfolios) + len(bad)
