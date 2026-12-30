"""Frozen synthetic cost checks. Each lamport amount has its own supplied cash value."""


def check(assess, sample):
    def valued(units, value):
        return dict(units=units, denomination="lamports", micro_usdc=value, included=False)

    # 500000 + (700 + 200 + 1100) + 118000 = 620000 debit.
    # 477500 - (700 + 200 + 1100) - (350 + 150) = 475000 recovery.
    # Inputs: setup value, exit network value, rent, entry network value.
    # Expected figures: entry room, fee room, net recovery, debit.
    vectors = (
        ("both equal",       1100, 350, 118000, 700, "within",  ( 0,  0, 475000, 620000)),
        ("entry +1",         1101, 350, 118000, 700, "outside", (-1, -1, 474999, 620001)),
        ("entry -1",         1099, 350, 118000, 700, "within",  ( 1,  1, 475001, 619999)),
        ("exit +1",          1100, 351, 118000, 700, "outside", ( 0, -1, 474999, 620000)),
        ("exit -1",          1100, 349, 118000, 700, "within",  ( 0,  1, 475001, 620000)),
        ("rent +1",          1100, 350, 118001, 700, "outside", (-1,  0, 475000, 620001)),
        ("rent -1",          1100, 350, 117999, 700, "within",  ( 1,  0, 475000, 619999)),
        ("rent to setup",    1101, 350, 117999, 700, "outside", ( 0, -1, 474999, 620000)),
        ("exit to setup",    1101, 349, 118000, 700, "outside", (-1,  0, 475000, 620001)),
        ("offset both",      1101, 349, 117999, 700, "within",  ( 0,  0, 475000, 620000)),
        ("entry unvalued",   1100, 350, 118000, None, "unresolved", None),
        ("exit unvalued",    1100, None, 118000, 700, "unresolved", None),
        ("rent unknown",     1100, 350, None, 700, "unresolved", None),
    )
    keys = ("entry_room", "fee_room", "net_recovery", "debit")
    for label, setup, exit_network, rent, entry_network, status, expected in vectors:
        packet = sample()
        if packet["par"] is not True:
            raise AssertionError("coupled checks require the par assumption")
        packet["terms"] = dict(
            principal=500000,
            entry_fees=dict(network=valued(5041, entry_network), priority=valued(1433, 200),
                            setup=valued(7913, setup), other=0),
            rent=rent, sale_minimum=477500,
            exit_fees=dict(network=valued(2537, exit_network), priority=valued(1081, 150),
                           setup=0, other=0),
        )
        result = assess(packet)
        if result["status"] != status:
            raise AssertionError((label, status, result["status"]))
        figures = result["figures"]
        if expected is None:
            if figures is not None:
                raise AssertionError((label, "unknown values must suppress figures"))
        else:
            got = tuple(figures[key] for key in keys)
            if any(type(n) is not int for n in got) or got != expected:
                raise AssertionError((label, expected, got))
    return len(vectors)
