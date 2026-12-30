"""Whole-cent price intervals for the two larger hypothetical caps only.

Reuse the proof in ../../round39/range_room/Note.md. The budget in units
of one tick times one step now uses the supplied cap in cents. The right
endpoint of the last interval is the largest feasible whole-cent price.
An empty list means no such endpoint exists.
"""
from fractions import Fraction


def _ceil(a, b):
    return -(-a // b)


def intervals(rule, extra, cap):
    """Return all merged inclusive integer-cent ranges at cap 80 or 82."""
    if type(cap) is not int or cap not in (80, 82):
        raise ValueError("Only the new 80 and 82 cent cases are in scope")
    if type(extra) is not int or extra not in (0, 200):
        raise ValueError("Expected the frozen extra charge in millionths")
    tick = Fraction(rule["tick"])
    step = Fraction(rule["step"])
    if tick <= 0 or step <= 0:
        raise ValueError("Positive step and tick required")
    unit = step * tick
    # Whole cost capacity before commission, divided by one tick-step.
    budget = Fraction(cap * 10_000 - extra, 1_001_000) // unit
    n_min = max(1, _ceil(Fraction(rule["minimum"]), step))
    n_max = Fraction(rule["maximum"]) // step
    funds = max(Fraction(rule["quote_min"]), Fraction(rule["min_funds"]))
    base = _ceil(max(Fraction(42, 100), funds), unit)
    stress = max(1, _ceil(funds, unit))
    upper = Fraction(rule["quote_max"]) // unit
    if n_max < n_min or min(upper, budget) < base:
        return []

    # An integer reference c cents gives k = ceil(a*c/b) buy ticks.
    a, b = 1001 * tick.denominator, 100_000 * tick.numerator
    k = max(_ceil(a, b), budget // (n_max + 1) + 1)
    last = budget // n_min
    result = []
    while k <= last:
        n = budget // k
        end = min(last, budget // n)
        # Largest affordable n is constant through end. Gross entry is n*k
        # tick-steps. Stress has floor(16983*k/20000) ticks. The upper quote
        # bound at entry also covers the lower stressed price.
        lo = max(k, _ceil(base, n), _ceil(_ceil(stress, n) * 20_000, 16_983))
        hi = min(end, upper // n)
        if lo <= hi:
            left, right = (lo - 1) * b // a + 1, hi * b // a
            if left <= right:
                if result and left <= result[-1][1] + 1:
                    result[-1] = (result[-1][0], right)
                else:
                    result.append((left, right))
        # The next reachable tick after this complete quotient block.
        k = _ceil((end * b // a + 1) * a, b)
    return result


def tests():
    """Compare complete synthetic grids with forward decimal enumeration."""
    from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, localcontext

    base = dict(tick="0.01001", step="1", minimum="1", maximum="150",
                quote_min="0.01", quote_max="5", min_funds="0.10", quote_step="0.1")
    variants = (
        {},  # Exact tick equality at every whole cent.
        dict(tick="0.3996"),  # Entry fits 80 cents before the extra fee only.
        dict(tick="0.40955"),  # Analogous crossing at 82 cents.
        dict(step="0.5", minimum="0.8", maximum="0.9"),
        dict(step="0.03", minimum="0.11", maximum="1.84", tick="0.0023"),
        dict(step="0.1", minimum="0.2", tick="0.03", min_funds="0.61"),
        dict(tick="0.0000005005", quote_min="0.4"),
        dict(quote_max="0.60", tick="0.01"),
        dict(quote_max="0.41"),
        dict(tick="0.17", quote_min="0", min_funds="0"),
    )
    count = 0
    with localcontext() as ctx:
        ctx.prec = 60
        for index, changes in enumerate(variants):
            rule = {k: D(v) for k, v in dict(base, **changes).items()}
            tick, step = rule["tick"], rule["step"]
            for cap in (80, 82):
                for extra in (0, 200):
                    expected = []
                    budget = D(cap) / 100 - D(extra) / 1_000_000
                    # Beyond this bound even one step at raw price exceeds cap.
                    for c in range(1, int(D(cap) / step) + 2):
                        ref = D(c) / 100
                        buy = (ref * D("1.001") / tick).to_integral_value(
                            rounding=ROUND_CEILING) * tick
                        quantity = (budget // (buy * step * D("1.001"))) * step
                        if not rule["minimum"] <= quantity <= rule["maximum"]:
                            continue
                        if quantity * buy < D("0.42"):
                            continue
                        stop = (buy * D("0.85") * D("0.999") / tick).to_integral_value(
                            rounding=ROUND_FLOOR) * tick
                        if any(p <= 0 or p * quantity < rule["min_funds"]
                               or not rule["quote_min"] <= p * quantity <= rule["quote_max"]
                               for p in (buy, stop)):
                            continue
                        if expected and expected[-1][1] + 1 == c:
                            expected[-1] = (expected[-1][0], c)
                        else:
                            expected.append((c, c))
                    actual = intervals(rule, extra, cap)
                    if actual != expected:
                        raise AssertionError((index, cap, extra, expected, actual))
                    if index == 0:
                        # One more cent drops the lot from two steps to one.
                        # The 42-cent principal threshold can be regained later.
                        known = {80: [(2, 39), (42, 79)], 82: [(2, 40), (42, 81)]}
                        if actual != known[cap]:
                            raise AssertionError(("gap or terminal cent lost", cap, extra))
                    count += 1
    return count
