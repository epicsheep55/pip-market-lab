"""In-memory checks for exact binding after reserve, tier or rate changes."""


def tests(project) -> int:
    seed = dict(bound=True, amount=600_000, buy_min=595_500, sell_in=595_500,
                sell_min=591_034, btc_change_pct="0", sol_change_pct="0",
                volatility_pct="5", liquidity_usd="50000", sol_usd="60",
                usdc_usd="1", reserve=1_508_950, rent=754_475, spot_usd="1",
                token_decimals=6)
    calls = 0

    def check(status="hold", omit=None, **changes):
        nonlocal calls
        row = dict(seed, **changes)
        if omit is not None:
            del row[omit]
        result = project(row)
        calls += 1
        if type(result) is not dict or result.get("status") != status:
            raise AssertionError(("wrong projection status", calls, status))
        if (result.get("live_authority") is not False or
                any(k not in result or result[k] is not None
                    for k in ("actual_fee", "actual_profit", "eligibility"))):
            raise AssertionError(("unwarranted economic conclusion", calls))
        if status == "conditional":
            if (result["reference"]["risk_ok"] is not False
                    or result["ceiling"]["risk_ok"] is not True
                    or result["ceiling"]["restores"] is not False):
                raise AssertionError(("coverage confused with approval", calls))

    check("conditional")
    # Each lamport at $60 costs 0.06 microdollars. The first reserve
    # leaves 600000.02 for principal. The next leaves just 599999.96.
    check("conditional", reserve=3_283_333)
    check(reserve=3_283_334)
    check(reserve=3_283_334, amount=599_999)
    for rate in ("0.995", "1.005", "1.00000000000001"):
        check(usdc_usd=rate)
    for changed in (
        dict(bound=False), dict(bound=1), dict(amount=800_000), dict(amount=599_999),
        dict(amount=600_000.0), dict(sell_in=595_499), dict(buy_min=595_501),
        dict(sell_min=0), dict(sell_min=True), dict(sell_min=2**64),
        dict(liquidity_usd="49999"), dict(volatility_pct="13"),
        dict(sol_usd="NaN"), dict(rent=None), dict(reserve=None),
        dict(stale=True), dict(fresh=False), dict(executed=True), dict(verified_trades=1),
        dict(actual_fee=0), dict(actual_profit=0), dict(eligibility=True),
        dict(refund=754_475), dict(extra="unrecognized"),
    ):
        check(**changed)
    for key in ("bound", "amount", "buy_min", "sell_in", "sell_min", "sol_usd",
                "usdc_usd", "spot_usd", "token_decimals", "rent", "reserve"):
        check(omit=key)
    return calls
