"""Fixed 62-cent ticket diagnostics. Each variant recomputes the largest lot.

See runs/brief29/margin/check.py:54-66 and teams/quantity_hold/replay.py:168-192.
Use exact rational arithmetic, including comparisons at continuous base size.
The model never tries a smaller lot after a minimum, maximum or stress failure.
"""
from decimal import Decimal
from fractions import Fraction


def effects(price, rule, extra):
    """Return seven fit flags for one positive completed close and one fixed fee."""
    if type(extra) is not int or extra not in (0, 200):
        raise ValueError("unexpected fixed charge")
    close = Fraction(price)
    tick, step, minimum, maximum, funds, quote_min, quote_max = (
        Fraction(rule[k]) for k in
        ("tick", "step", "minimum", "maximum", "min_funds", "quote_min", "quote_max")
    )
    if min(close, tick, step) <= 0:
        raise ValueError("nonpositive price or increment")
    value_floor = max(funds, quote_min)
    cap = Fraction(62, 100)
    budget = cap - Fraction(extra, 1_000_000)
    commission = Fraction(1001, 1000)
    adjusted = close * Fraction(1001, 1000)
    buy = -(-adjusted // tick) * tick
    unadjusted = -(-close // tick) * tick

    def fits(unit_price, principal_limit, continuous=False):
        # The step is enforced by construction unless explicitly removed.
        units = (principal_limit / unit_price if continuous
                 else (principal_limit // (unit_price * step)) * step)
        if not minimum <= units <= maximum:
            return False
        principal = units * unit_price
        if principal < Fraction(42, 100) or not value_floor <= principal <= quote_max:
            return False
        stress = (unit_price * Fraction(85 * 999, 100 * 1000) // tick) * tick
        return stress > 0 and value_floor <= stress * units <= quote_max

    limit = budget / commission
    return {
        "original": fits(buy, limit),
        "no_extra": fits(buy, cap / commission),
        "no_commission": fits(buy, budget),
        "no_fees": fits(buy, cap),
        "no_buy_tick": fits(adjusted, limit),
        "no_buy_adverse": fits(unadjusted, limit),
        "no_step": fits(buy, limit, continuous=True),
    }


def tests():
    """Synthetic arithmetic only. Each comparison is a separate expected flag."""
    defaults = dict(tick=".0001", step=".1", minimum=".1", maximum="100",
                    min_funds=".1", quote_min=".1", quote_max="100", quote_step=".001")
    count = 0

    def verify(price, extra, expected, **changes):
        nonlocal count
        rule = {key: Decimal(value) for key, value in dict(defaults, **changes).items()}
        result = effects(Decimal(price), rule, extra)
        for name, flag in expected.items():
            if result[name] is not flag:
                raise AssertionError((price, extra, changes, name, flag, result))
            count += 1

    names = ("original", "no_extra", "no_commission", "no_fees", "no_buy_tick",
             "no_buy_adverse", "no_step")
    verify("1", 200, dict.fromkeys(names, True))

    # 0.6 units at 1.0321 cost 0.61987926 before the extra. The extra reduces
    # the largest affordable size to 0.5. This can hurt a minimum or help a maximum.
    verify("1.031", 200, dict(zip(names, (False, True, True, True, False, True, False))),
           minimum=".6")
    verify("1.031", 200, dict(original=True, no_extra=False, no_commission=False,
                              no_fees=False, no_step=False), maximum=".5")
    verify("1.031", 0, dict(original=False, no_extra=False), maximum=".5")

    # 0.6 at 1.0332 costs 0.61992 before either charge. Both must be removed.
    verify("1.0321", 200, dict(original=False, no_extra=False, no_commission=False,
                               no_fees=True), minimum=".6")
    verify("1.031", 0, dict(original=False, no_buy_tick=True, no_buy_adverse=False),
           minimum=".6", tick=".01")
    verify("1.0321", 0, dict(original=False, no_buy_tick=False, no_buy_adverse=True),
           minimum=".6")

    # Removing the step alone preserves the base bounds, stress tick and value limits.
    verify(".35", 0, dict(original=False, no_step=True), step="1", minimum="1")
    verify(".35", 0, dict(no_step=False), step="1", minimum="1", maximum="1")
    verify(".49", 0, dict(original=False, no_step=False, no_buy_tick=False), tick=".5")
    verify(".99", 0, dict(no_step=False), tick=".01", min_funds=".52028")
    verify(".99", 0, dict(no_step=False), tick=".01", quote_min=".52028")
    verify(".99", 0, dict(original=True, no_step=False), tick=".01", quote_max=".61")

    # Stress price is 0.8491, so 0.6 units return 0.50946 before any sale charge.
    verify(".999", 0, dict(original=True), quote_min=".50946", min_funds=".50946")
    verify(".999", 0, dict(original=False), quote_min=".509461")
    verify(".999", 0, dict(original=False), min_funds=".509461")
    verify(".4195", 0, dict(original=True), step="1")
    verify(".4194", 0, dict(original=False), step="1")
    return count
