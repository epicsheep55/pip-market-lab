"""Independent integer witnesses at par. One unit is one millionth of USDC."""


def challenge(principal, back, buy, sell, held, r):
    """Check eight reported quantities by inequalities and cash conservation."""
    assert all(type(x) is int and x >= 0 for x in (principal, back, buy, sell, held))
    assert principal > 0
    for key in ("need95", "delta95", "debit", "recover", "cash_delta", "fee_loss"):
        assert type(r[key]) is int, key

    def reaches95(proceeds, entry_fee, exit_fee):
        return 20 * (proceeds - entry_fee - exit_fee) >= 19 * principal

    boundary = r["need95"]
    assert reaches95(boundary, buy, sell) and not reaches95(boundary - 1, buy, sell), "need95"
    assert back - r["delta95"] == boundary, "delta95"

    # Use cash movements on the two legs. No deposit returns implicitly.
    balance_after_entry = 8_000_000 - held - principal - buy
    assert r["debit"] + balance_after_entry == 8_000_000, "debit"
    assert balance_after_entry + r["recover"] - sell == 8_000_000, "recover"
    assert balance_after_entry + back - sell == 8_000_000 + r["cash_delta"], "cash_delta"
    assert back - sell + r["fee_loss"] == principal + buy, "fee_loss"
    assert r["cap_ok"] is (balance_after_entry >= 7_380_000), "cap_ok"

    equal = r["equal_cap"]
    if equal is None:
        assert not reaches95(back, 0, 0), "zero fee already sufficient"
    else:
        assert type(equal) is int and equal >= 0, "invalid equal cap"
        assert reaches95(back, equal, equal), "equal fee too high"
        assert not reaches95(back, equal + 1, equal + 1), "equal fee too low"
    return 8


def tests():
    """Count synthetic examples and deliberate false reports, not individual fields."""
    # 95% of 500001 is 475000.95. A sale of 475041 just covers the
    # threshold and 40 in fees, while leaving 144982 less spendable cash.
    args = (500_001, 475_041, 17, 23, 119_982)
    base = dict(need95=475_041, delta95=0, debit=620_000, recover=620_023,
                cash_delta=-144_982, fee_loss=25_000, cap_ok=True, equal_cap=20)
    checks = [
        (args, base),
        ((500_001, 475_040, 17, 23, 119_982),
         base | dict(delta95=-1, cash_delta=-144_983, fee_loss=25_001, equal_cap=19)),
        # Shift one unit from exit to entry. Recovery is unchanged but the
        # all-in purchase exceeds the limit by exactly one.
        ((500_001, 475_041, 18, 22, 119_982), base | dict(debit=620_001, cap_ok=False)),
        ((500_001, 475_041, 17, 23, 119_983),
         base | dict(debit=620_001, recover=620_024, cash_delta=-144_983, cap_ok=False)),
        ((500_001, 475_041, 17, 23, 0),
         base | dict(debit=500_018, recover=500_041, cash_delta=-25_000)),
        ((500_001, 500_041, 17, 23, 119_982),
         base | dict(delta95=25_000, fee_loss=0, cash_delta=-119_982, equal_cap=12_520)),
        ((500_001, 620_023, 17, 23, 119_982),
         base | dict(delta95=144_982, fee_loss=-119_982, cash_delta=0, equal_cap=72_511)),
    ]
    # An impossible fee budget differs from an exactly zero allowance.
    for shift, equal in ((-1, None), (0, 0), (1, 0), (2, 1)):
        checks.append(((500_001, 475_001 + shift, 0, 0, 0),
                       dict(need95=475_001, delta95=shift, debit=500_001, recover=500_001,
                            cash_delta=shift - 25_000, fee_loss=25_000 - shift,
                            cap_ok=True, equal_cap=equal)))
    for inputs, record in checks:
        assert challenge(*inputs, record) == 8

    false_claims = [
        {"need95": 475_040, "delta95": 1}, {"delta95": -1}, {"debit": 500_018},
        {"recover": 500_041}, {"cash_delta": -25_000}, {"fee_loss": 144_982},
        {"cap_ok": False}, {"equal_cap": 19}, {"equal_cap": 21}, {"equal_cap": None},
        {"delta95": False}, {"cap_ok": 1},
    ]
    for mutation in false_claims:
        try:
            challenge(*args, base | mutation)
        except AssertionError:
            continue
        raise AssertionError(("False report accepted", mutation))
    return len(checks) + len(false_claims)
