"""Synthetic deposit sensitivities in micro-USDC. No market observations.

An additional unit of refundable rent reduces entry headroom and liquid cash
by one. No refund or income is presumed. Net recovery excludes the reserve.
"""


def corners():
    """Freeze three independent fee and sale combinations at cap minus/plus one."""
    cases = []
    for sale, fee, cap in (
        (500_000, 12_500, 107_500),
        (515_000, 20_000, 100_000),
        (475_000, 0, 120_000),
    ):
        for delta, expected in ((-1, "within"), (0, "within"), (1, "outside")):
            cases.append(dict(sale=sale, entry=fee, exit_fee=fee, rent=cap + delta,
                              expected=expected))
    return cases


def check(assess, sample):
    """Test only the effect of varying rent while recovery is exactly at its floor."""
    cases = corners()
    for case in cases:
        packet = sample()
        terms = packet["terms"]
        terms["entry_fees"]["network"] = case["entry"]
        terms["exit_fees"]["network"] = case["exit_fee"]
        terms["sale_minimum"] = case["sale"]
        terms["rent"] = case["rent"]
        result = assess(packet)
        if result["status"] != case["expected"]:
            raise AssertionError((case, "status", result["status"]))
        debit = 500_000 + case["entry"] + case["rent"]
        expected = dict(debit=debit, entry_room=620_000 - debit,
                        fee_room=0, net_recovery=475_000)
        figures = result["figures"]
        for key, value in expected.items():
            if figures is None or type(figures[key]) is not int or figures[key] != value:
                raise AssertionError((case, key, value, None if figures is None else figures[key]))
    return len(cases)
