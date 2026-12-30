"""Exact conditional price checks. No price archive or external module is loaded."""
from decimal import Decimal
from fractions import Fraction as F
from math import ceil, floor


def original(price, rule, extra):
    """Integer translation of margin/check.py:fit and quantity_hold/replay.py:bounds."""
    if price <= 0:
        return False
    # The reference price is not rounded to cents. Ceil only the adjusted buy.
    pn, pd = price.as_integer_ratio()
    tn, td = rule["tick"].as_integer_ratio()
    sn, sd = rule["step"].as_integer_ratio()
    buy_ticks = -(-(pn * td * 1001) // (pd * tn * 1000))
    # Dollars for one tick times one lot are (tn*sn)/(td*sd). In millionths
    # the 0.1% commission makes the multiplier exactly 1,001,000.
    numerator, denominator = tn * sn, td * sd
    lots = (620_000 - extra) * denominator // (1_001_000 * buy_ticks * numerator)
    units = F(lots * sn, sd)
    gross = F(lots * buy_ticks * numerator, denominator)
    if gross < F(42, 100) or not rule["minimum"] <= units <= rule["maximum"]:
        return False
    # Step divisibility follows from integer lots. The quote step does not
    # round either gross value. Apply the stop to the adjusted purchase.
    stress_ticks = buy_ticks * 85 * 999 // 100_000
    stress = F(lots * stress_ticks * numerator, denominator)
    return stress_ticks > 0 and all(
        value >= rule["min_funds"] and rule["quote_min"] <= value <= rule["quote_max"]
        for value in (gross, stress)
    )


def challenge(rule, extra, intervals):
    """Count distinct tested cents. Certify the rest using monotone bounds."""
    intervals = list(intervals)
    probes = {}

    def probe(cent, expected):
        if cent <= 0:
            return
        if cent not in probes:
            probes[cent] = original(F(cent, 100), rule, extra)
        assert probes[cent] is expected, (cent, expected, extra)

    # Independent range proof. All products below are in integer tick-lots.
    # The largest feasible quantity falls with the reference. Both adjusted
    # prices rise. Cross the endpoint extrema to bound ALL intermediate values.
    tick, step = F(rule["tick"]), F(rule["step"])
    unit = tick * step
    min_lots, max_lots = ceil(F(rule["minimum"]) / step), floor(F(rule["maximum"]) / step)
    budget = floor(F(620_000 - extra, 1_001_000) / unit)
    stress_min = ceil(max(F(rule["min_funds"]), F(rule["quote_min"])) / unit)
    entry_min = max(ceil(F(42, 100) / unit), stress_min)
    high = floor(F(rule["quote_max"]) / unit)
    # Above this price even the first permitted whole lot exceeds budget.
    end = floor((budget // min_lots) * tick * 100_000 / 1001)

    def certify(lo, hi, expected):
        if lo > hi:
            return
        for cent in {lo, hi, (lo + hi) // 2}:
            probe(cent, expected)
        todo = [(lo, hi)]
        while todo:
            left, right = todo.pop()
            if right - left <= 2:
                for cent in range(left, right + 1):
                    probe(cent, expected)
                continue
            a = ceil(F(left * 1001, 100_000) / tick)
            b = ceil(F(right * 1001, 100_000) / tick)
            few, many = budget // b, budget // a
            low_stress, high_stress = a * 84915 // 100_000, b * 84915 // 100_000
            # Stress never exceeds buy, so entry upper bound also covers it.
            always = (min_lots <= few <= many <= max_lots and
                      few * a >= entry_min and many * b <= high and
                      low_stress > 0 and few * low_stress >= stress_min)
            never = (many < min_lots or few > max_lots or many * b < entry_min or
                     few * a > high or high_stress == 0 or many * high_stress < stress_min)
            if always or never:
                assert always is expected and never is not expected, (left, right, expected)
            else:
                mid = (left + right) // 2
                todo.extend(((left, mid), (mid + 1, right)))

    previous = 0
    for lo, hi in intervals:
        assert type(lo) is int and type(hi) is int and 1 <= lo <= hi <= end
        assert not previous or lo > previous + 1, "Intervals must be disjoint and merged"
        for cent in (lo, hi):
            probe(cent, True)
        for cent in (lo - 1, hi + 1):
            probe(cent, False)
        certify(previous + 1, lo - 1, False)
        certify(lo, hi, True)
        previous = hi
    certify(previous + 1, end, False)
    probe(end + 1, False)
    return len(probes)


def tests():
    """Synthetic counterexamples only. Count inputs, not internal probes."""
    d = Decimal
    r = dict(minimum=d(1), maximum=d(1000), step=d(1), tick=d(".00001"),
             quote_min=d(".0001"), quote_max=d(10), min_funds=d(".0001"), quote_step=d(1))
    cases = [
        # The 31-cent reference admits the base minimum but its single lot
        # falls short of 42 cents. Two lots fit at 30 cents; one fits at 42.
        (".30", {}, 0, True), (".31", {}, 0, False), (".42", {}, 0, True),
        (".41958", {}, 0, True), (".41957", {}, 0, False),
        # Gross 0.42042 stresses to exactly 0.35699 after tick flooring.
        (".42", {"min_funds": d(".35699")}, 0, True),
        (".42", {"min_funds": d(".357")}, 0, False),
        (".42", {"quote_min": d(".357")}, 0, False),
        (".42", {"quote_max": d(".420419")}, 0, False),
        (".30", {"maximum": d(1)}, 0, False),
        (".6187", {}, 0, True), (".6187", {}, 200, False),
        (".1", {"tick": d(1), "minimum": d(".5"), "step": d(".5")}, 0, False),
    ]
    for price, changes, extra, expected in cases:
        assert original(d(price), r | changes, extra) is expected, (price, changes, extra)
    assert challenge(r, 0, [(1, 30), (42, 61)]) > 0
    assert challenge(r | {"min_funds": d(1)}, 200, []) > 0
    # Merging the gap still gets both exterior endpoints and neighbors right.
    # Omitting the second band also passes local checks on the first band.
    for wrong in ([(1, 61)], [(1, 30)], [(42, 61)], []):
        try:
            challenge(r, 0, wrong)
        except AssertionError:
            continue
        raise AssertionError(("False interval accepted", wrong))
    return len(cases) + 6
