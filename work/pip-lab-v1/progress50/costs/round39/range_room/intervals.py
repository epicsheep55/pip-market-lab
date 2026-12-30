"""Exact whole-cent inversion of the fixed historical ticket. No price inputs."""
from fractions import Fraction


def _ceil(a, b):
    return -(-a // b)


def intervals(rule, extra):
    """All feasible positive integer reference cents, sorted, inclusive and merged."""
    if type(extra) is not int or extra not in (0, 200):
        raise ValueError("Expected the frozen extra charge in millionths")
    tick, step = Fraction(rule["tick"]), Fraction(rule["step"])
    unit = tick * step
    if tick <= 0 or step <= 0:
        raise ValueError("Tick and step must be positive")

    # With buy tick k and largest affordable step count n,
    # n = floor(budget / k). Flooring the fixed budget first is exact.
    budget = Fraction(620_000 - extra, 1_001_000) // unit
    nmin = max(1, _ceil(Fraction(rule["minimum"]), step))
    nmax = Fraction(rule["maximum"]) // step
    if nmax < nmin:
        return []

    # Funds and quote bounds constrain products of tick and step counts.
    # The 42-cent principal floor applies only on entry. The stress price
    # must be positive even if both minimum quote constraints were zero.
    lower = max(Fraction(rule["min_funds"]), Fraction(rule["quote_min"]))
    buy_min = _ceil(max(lower, Fraction(42, 100)), unit)
    stress_min = max(1, _ceil(lower, unit))
    upper = Fraction(rule["quote_max"]) // unit
    if upper < buy_min or budget < buy_min:
        return []

    # For integer reference cents c, k = ceil(a*c / b).
    a, b = 1001 * tick.denominator, 100_000 * tick.numerator
    k = max(_ceil(a, b), budget // (nmax + 1) + 1)
    last = budget // nmin
    merged = []
    while k <= last:
        n = budget // k
        end = min(last, budget // n)
        # Stress tick j = floor(16983*k/20000). Since 0 <= j <= k,
        # meeting the quote maximum at entry also meets it under stress.
        first_stress = _ceil(stress_min, n)
        lo = max(k, _ceil(buy_min, n), _ceil(20_000 * first_stress, 16_983))
        hi = min(end, upper // n)
        if lo <= hi:
            left = (lo - 1) * b // a + 1
            right = hi * b // a
            if left <= right:
                if merged and left <= merged[-1][1] + 1:
                    merged[-1] = (merged[-1][0], right)
                else:
                    merged.append((left, right))
        # Jump to the first reachable tick past the entire quotient block.
        # This also skips empty tick runs when the tick is finer than a cent.
        k = _ceil(a * (end * b // a + 1), b)
    return merged


def _direct(rule, extra, cents):
    """Independent forward arithmetic on tiny synthetic grids only."""
    from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR

    t, s = rule["tick"], rule["step"]
    buy = (D(cents) / 100 * D("1.001") / t).to_integral_value(rounding=ROUND_CEILING) * t
    count = (D("0.62") - D(extra) / 1_000_000) // (buy * s * D("1.001"))
    quantity = count * s
    if quantity <= 0 or not rule["minimum"] <= quantity <= rule["maximum"]:
        return False
    if quantity * buy < D("0.42"):
        return False
    stress = (buy * D("0.85") * D("0.999") / t).to_integral_value(rounding=ROUND_FLOOR) * t
    for price in (buy, stress):
        gross = quantity * price
        if (price <= 0 or gross < rule["min_funds"]
                or not rule["quote_min"] <= gross <= rule["quote_max"]):
            return False
    return True


def tests():
    """Count complete synthetic grid comparisons, once per fixture and charge."""
    from decimal import Decimal as D, localcontext

    base = dict(tick="0.01", step="1", minimum="1", maximum="500",
                min_funds="0.1", quote_min="0.01", quote_max="20", quote_step="0.3")
    variants = (
        {},                                      # two distinct feasible components
        dict(tick="0.01001"),                    # exact entry tick boundaries
        dict(tick="0.17", min_funds="0", quote_min="0"),
        dict(tick="0.0000005005", min_funds="0.31"),  # stress tick equality
        dict(step="0.03", minimum="0.031", maximum="1.004"),
        dict(step="0.07", minimum="0.19", maximum="0.20"),  # no allowed step
        dict(tick="0.031", step="0.2", quote_min="0.4"),
        dict(tick="0.003", step="0.05", quote_max="0.51"),
        dict(tick="0.0001", step="0.02", minimum="0.02", min_funds="0.51"),
        dict(tick="0.0003", step="0.04", minimum="0.2", maximum="1.34"),
        dict(tick="0.6193", step="0.5", minimum="0.5"),
        dict(tick="0.6193", step="0.5", minimum="0.5", quote_max="0.4"),
    )
    count = 0
    with localcontext() as ctx:
        ctx.prec = 60
        for i, changes in enumerate(variants):
            rule = {k: D(v) for k, v in dict(base, **changes).items()}
            # Beyond this point even one step at the raw price exceeds 62 cents.
            stop = int(D(62) / rule["step"]) + 2
            for extra in (0, 200):
                expected = []
                for cent in range(1, stop):
                    if _direct(rule, extra, cent):
                        if expected and cent == expected[-1][1] + 1:
                            expected[-1] = (expected[-1][0], cent)
                        else:
                            expected.append((cent, cent))
                actual = intervals(rule, extra)
                if actual != expected:
                    raise AssertionError((i, extra, expected, actual))
                if i == 0 and actual != [(1, 29), (41, 60)]:
                    raise AssertionError("Expected an internal gap")
                count += 1
    return count
