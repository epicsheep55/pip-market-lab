"""Net-dollar distribution of funded schedules for one case and design."""
from decimal import Context, Decimal, ROUND_HALF_EVEN


SCALE = 10**12


def _ratio(numerator, denominator):
    # Keep integers exact until the last division. Use a private decimal context
    # so the caller's precision and rounding cannot change this report.
    precision = max(64, len(str(abs(numerator))) + 40)
    ctx = Context(prec=precision, rounding=ROUND_HALF_EVEN)
    return format(ctx.divide(Decimal(numerator), Decimal(denominator)), "f")


def analyze(nets, observed):
    if not nets:
        raise ValueError("no funded schedules to summarize")
    if type(observed) is not int or any(type(x) is not int for x in nets):
        raise TypeError("expected integer net amounts in trillionths of a dollar")
    ordered = sorted(nets)
    n = len(ordered)
    below = sum(x < observed for x in ordered)
    ties = ordered.count(observed)
    middle_sum = ordered[(n - 1) // 2] + ordered[n // 2]
    return {
        "mean": _ratio(sum(ordered), n * SCALE),
        "median": _ratio(middle_sum, 2 * SCALE),
        "p10": _ratio(ordered[(n - 1) // 10], SCALE),
        "p90": _ratio(ordered[(9 * n - 1) // 10], SCALE),
        "wins": sum(x > 0 for x in ordered),
        "below": below,
        "ties": ties,
        "rank_pct": _ratio(50 * (2 * below + ties), n),
    }
