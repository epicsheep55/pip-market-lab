"""Fixed effective caps in cents. The 82-cent comparison exceeds 10% of $8."""
from decimal import Decimal as D, localcontext


def _reason(price, units, rule):
    # Reproduce teams/quantity_hold/replay.py bounds in its original order.
    gross = units * price
    if price <= 0:
        return "zero_price"
    if units < rule["minimum"]:
        return "base_min"
    if units > rule["maximum"]:
        return "base_max"
    if units % rule["step"]:
        return "base_step"
    if gross < rule["min_funds"]:
        return "min_funds"
    if gross < rule["quote_min"]:
        return "quote_min"
    if gross > rule["quote_max"]:
        return "quote_max"
    return None


def evaluate(price, rule, extra, cap):
    """Use the largest affordable step count without backing down after rejection."""
    if type(cap) is not int or cap not in (62, 80, 82):
        raise ValueError("Expected an effective study cap in cents")
    if type(extra) is not int or extra not in (0, 200) or not price.is_finite() or price <= 0:
        raise ValueError("Invalid fixed charge or reference")
    with localcontext() as ctx:
        ctx.prec = 64
        budget = D(cap) / 100
        fixed = D(extra) / 1_000_000
        step, tick = rule["step"], rule["tick"]
        # runs/brief29/margin/check.py fit. Raise to the next buy tick only
        # when the adverse price is strictly between ticks.
        buy_ticks, remainder = divmod(price * D("1.001"), tick)
        buy = (buy_ticks + int(remainder != 0)) * tick
        step_cost = buy * step * D("1.001")
        n = int((budget - fixed) // step_cost)
        units = n * step
        principal = buy * units
        debit = principal * D("1.001") + fixed
        assert debit <= budget < debit + step_cost
        # Candidate debit, including on rejection, is not a cash posting.
        status = "principal" if principal < D(".42") else _reason(buy, units, rule)
        if status is None:
            stress = (buy * D(".85") * D(".999") // tick) * tick
            reason = _reason(stress, units, rule)
            status = "stress_" + reason if reason else "ok"
        return dict(status=status, n=n, principal=principal, debit=debit)


def tests():
    base = dict(tick=D(".01"), step=D(1), minimum=D(1), maximum=D(1000),
                min_funds=D(".01"), quote_min=D(".01"), quote_max=D(1000),
                quote_step=D(".17"))

    def result(price=".099", cap=80, extra=0, **changes):
        rule = {**base, **{key: D(value) for key, value in changes.items()}}
        return evaluate(D(price), rule, extra, cap)

    # 7 steps cost $0.7007, 8 cost $0.8008. A maximum of 7 makes the
    # largest-affordable policy fail at 82 cents despite a valid smaller lot.
    ten_percent = min(82, 800 // 10)
    checks = {
        "baseline": result(cap=62, maximum=7)["n"] == 6,
        "10 percent controls": result(cap=ten_percent, maximum=7) ==
            dict(status="ok", n=7, principal=D(".70"), debit=D(".7007")),
        "larger cap violates maximum": result(cap=82, maximum=7) ==
            dict(status="base_max", n=8, principal=D(".80"), debit=D(".8008")),
        "82 cents effective": result(cap=82)["status"] == "ok" and result(cap=82)["n"] == 8,
        "base minimum restored": result(minimum=8)["status"] == "base_min"
                                  and result(cap=82, minimum=8)["status"] == "ok",
        "principal floor inclusive": result(".419")["status"] == "ok",
        "principal precedes base": result(".409", minimum=2)["status"] == "principal",
        "base precedes funds": result(minimum=8, min_funds=".77")["status"] == "base_min",
        "maximum precedes quote": result(maximum=6, quote_max=".69")["status"] == "base_max",
        "off step": _reason(D(".1"), D("7.1"), base) == "base_step",
        "funds before quote": result(min_funds=".71", quote_min=".71")["status"] == "min_funds",
        "quote lower": result(quote_min=".71")["status"] == "quote_min",
        "quote upper": result(quote_max=".69")["status"] == "quote_max",
        "stress zero": result(".009")["status"] == "stress_zero_price",
        "stress funds before quote": result(min_funds=".57", quote_min=".57")["status"]
                                      == "stress_min_funds",
        "stress quote": result(quote_min=".57")["status"] == "stress_quote_min",
        "inclusive limits": result(minimum=7, maximum=7, min_funds=".56", quote_min=".56",
                                   quote_max=".70")["status"] == "ok",
        "unrounded charge": result(".7983", tick=".0001")["debit"] == D(".7998991"),
        "extra displaces step": result(".7983", tick=".0001", extra=200) ==
            dict(status="principal", n=0, principal=D(0), debit=D(".0002")),
        "no quote increment rounding": result(extra=200)["debit"] == D(".7009"),
        "exact tick": result(".5", tick=".0005")["principal"] == D(".5005"),
        "fractional step count": result(step=".25")["n"] == 31,
    }
    for name, passed in checks.items():
        assert passed, name
    return len(checks)
