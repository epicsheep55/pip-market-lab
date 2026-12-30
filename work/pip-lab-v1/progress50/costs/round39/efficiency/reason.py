"""Independent first refusal and overlapping size flags for a fixed 62-cent cap."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext


def _bounds(price, units, rule):
    # teams/quantity_hold/replay.py: bounds(..., fractional=False). Quote
    # increments are not settlement rounding for a base-sized order.
    if price <= 0:
        return "zero_price"
    if units < rule["minimum"]:
        return "base_min"
    if units > rule["maximum"]:
        return "base_max"
    if units % rule["step"]:
        return "base_step"
    gross = units * price
    if gross < rule["min_funds"]:
        return "min_funds"
    if gross < rule["quote_min"]:
        return "quote_min"
    if gross > rule["quote_max"]:
        return "quote_max"
    return None


def evaluate(price, rule, extra):
    # runs/brief29/margin/check.py: fit tests the principal *before* bounds.
    # At $8 both allowed charges leave room for the floor before lot rounding.
    if type(extra) is not int or extra not in (0, 200) or price <= 0:
        raise ValueError("invalid charge or reference price")
    with localcontext() as ctx:
        ctx.prec = 50
        cap = D(".62")
        fixed = D(extra) / 1000000
        tick, step = rule["tick"], rule["step"]
        buy = (price * D("1.001") / tick).to_integral_value(rounding=ROUND_CEILING) * tick
        per_lot = buy * step * D("1.001")
        n = int((cap - fixed) // per_lot)
        assert n * per_lot + fixed <= cap < (n + 1) * per_lot + fixed
        units = n * step
        principal = buy * units
        stress = (buy * D(".85") * D(".999") / tick).to_integral_value(rounding=ROUND_FLOOR) * tick
        below_base = units < rule["minimum"]
        below_floor = principal < D(".42")
        status = "principal" if below_floor else _bounds(buy, units, rule)
        if status is None:
            reason = _bounds(stress, units, rule)
            status = "stress_" + reason if reason else "ok"
        return dict(status=status, n=n, buy=buy, principal=principal, stress=stress,
                    below_base=below_base, below_floor=below_floor)


def tests():
    rules = dict(minimum=D(1), maximum=D(1000), step=D(1), tick=D(".01"),
                 min_funds=D(".01"), quote_min=D(".01"), quote_max=D(1000),
                 quote_step=D(".17"))

    def fit(ref, fee=0, **changes):
        return evaluate(D(ref), {**rules, **{k: D(v) for k, v in changes.items()}}, fee)

    equal = fit(".419")
    overlap = fit(".409", minimum="2", min_funds=".5")
    floor_only = fit(".409")
    base_only = fit(".099", minimum="7", min_funds=".7")
    no_lots = fit(".619")
    charged = fit(".6186", 200, tick=".0001")
    uncharged = fit(".6186", tick=".0001")
    checks = {
        "exact principal": equal == dict(status="ok", n=1, buy=D(".42"), principal=D(".42"),
                                        stress=D(".35"), below_base=False, below_floor=False),
        "first failure wins": overlap["status"] == "principal" and overlap["below_base"]
                              and overlap["below_floor"],
        "principal alone": floor_only["status"] == "principal" and not floor_only["below_base"],
        "base before funds": base_only["status"] == "base_min" and base_only["below_base"]
                             and not base_only["below_floor"],
        "zero lots": no_lots["n"] == 0 and no_lots["status"] == "principal"
                     and no_lots["below_base"] and no_lots["below_floor"],
        "buy maximum": fit(".099", maximum="5", quote_max=".59")["status"] == "base_max",
        "off step guard": _bounds(D(".1"), D("5.1"), rules) == "base_step",
        "funds before quote": fit(".099", min_funds=".61", quote_min=".61")["status"] == "min_funds",
        "buy quote minimum": fit(".099", quote_min=".61")["status"] == "quote_min",
        "buy quote maximum": fit(".099", quote_max=".59")["status"] == "quote_max",
        "stress minimum": fit(".099", min_funds=".49", quote_min=".49")["status"] == "stress_min_funds",
        "stress quote": fit(".099", quote_min=".49")["status"] == "stress_quote_min",
        "stress zero": fit(".009")["status"] == "stress_zero_price",
        "inclusive gross limits": fit(".099", min_funds=".48", quote_min=".48", quote_max=".60",
                                      minimum="6", maximum="6")["status"] == "ok",
        "commission and tick": uncharged["principal"] == D(".6193") and uncharged["status"] == "ok",
        "additional charge displaces lot": charged["n"] == 0 and charged["status"] == "principal",
    }
    for label, passed in checks.items():
        assert passed, label
    return len(checks)
