"""One independent size decision using ideas/round25/critic/check.py gate terms."""
from decimal import Decimal as D, Inexact, localcontext


def _bounds(price, units, rule):
    if price <= 0 or price % rule["tick"]:
        return "tick"
    if units <= 0 or units % rule["step"]:
        return "step"
    if units < rule["minimum"]:
        return "base_min"
    if units > rule["maximum"]:
        return "base_max"
    value = price * units
    if value < rule["min_funds"]:
        return "funds"
    if value < rule["quote_min"]:
        return "quote_min"
    if value > rule["quote_max"]:
        return "quote_max"
    return ""


def quote(price: D, rule: dict[str, D], cap: D, micro: int):
    """The caller supplies the effective cap at this review. No prior lot is carried."""
    if type(price) is not D or not price.is_finite() or price <= 0:
        return None, "price"
    if type(cap) is not D or not cap.is_finite() or cap <= 0:
        return None, "cap"
    if type(micro) is not int or micro < 0:
        return None, "charge"
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.traps[Inexact] = True
        fixed = D(micro) / 1000000
        if cap <= fixed:
            return None, "cap"
        tick, step = rule["tick"], rule["step"]
        if not tick.is_finite() or not step.is_finite() or min(tick, step) <= 0:
            return None, "rule"
        # Use positive remainders so exact ticks are unchanged, including a
        # non-power-of-ten tick. Quote increments never round the principal.
        up = D("1.001")
        target = price * up
        rem = target % tick
        buy = target if not rem else target + (tick - rem)
        per_step = buy * step * up
        units = ((cap - fixed) // per_step) * step
        principal = units * buy
        debit = principal * up + fixed
        assert buy - tick < target <= buy
        assert debit <= cap < debit + per_step
        if principal < D(".42"):
            return None, "principal"
        reason = _bounds(buy, units, rule)
        if reason:
            return None, reason
        stressed = buy * D(".85") * D(".999")
        bid = stressed - stressed % tick
        assert bid <= stressed < bid + tick
        reason = _bounds(bid, units, rule)
        if reason:
            return None, "stress_" + reason
        return {"units": units, "buy": buy, "debit": debit}, ""


def tests() -> int:
    rule = dict(tick=D(".01"), step=D("1"), minimum=D("1"), maximum=D("1000"),
                min_funds=D(".01"), quote_min=D(".01"), quote_max=D("99"),
                quote_step=D(".17"))

    def request(price, cap=".62", micro=0, **changes):
        return quote(D(price), {**rule, **{k: D(v) for k, v in changes.items()}}, D(cap), micro)

    minimum = {"units": D(1), "buy": D(".42"), "debit": D(".42062")}
    assert request(".419", ".42062", 200) == (minimum, "")
    assert request(".419", ".420619999", 200) == (None, "principal")
    assert request(".409") == (None, "principal")
    assert request(".099", minimum="6", maximum="6", min_funds=".48",
                   quote_min=".48", quote_max=".60")[1] == ""
    assert request(".099", minimum="6.0001")[1] == "base_min"
    assert request(".099", maximum="5.9999")[1] == "base_max"
    assert request(".099", quote_max=".59999")[1] == "quote_max"
    assert request(".099", min_funds=".60001")[1] == "funds"
    assert request(".099", quote_min=".60001")[1] == "quote_min"
    assert request(".099", min_funds=".48001")[1] == "stress_funds"
    assert request(".099", quote_min=".48001")[1] == "stress_quote_min"
    assert request(".009")[1] == "stress_tick"
    assert request(".099", ".03", 30000)[1] == "cap"
    assert request(".099", ".029999", 30000)[1] == "cap"
    assert request("0")[1] == request("NaN")[1] == "price"
    assert request(".099", micro=True)[1] == "charge"
    assert request(".099", tick="0")[1] == "rule"
    assert request(".099", tick=".025")[0]["buy"] == D(".100")
    fine = dict(tick=".001", step=".001", minimum=".001")
    # 1.001 exactly on the tick must not become 1.002.
    assert request("1", **fine)[0]["buy"] == D("1.001")
    expected = ((0, ".619", ".619619"), (200, ".619", ".619819"),
                (600, ".618", ".619218"), (30000, ".589", ".619589"))
    for fee, units, debit in expected:
        assert request(".999", micro=fee, **fine) == (
            {"units": D(units), "buy": D(1), "debit": D(debit)}, "")
    return 19 + len(expected)
