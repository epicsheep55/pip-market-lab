"""Inclusive USD/SOL ceilings for one existing quantity, without repricing a trade."""
from fractions import Fraction
from math import ceil


def evaluate(c):
    rate = c["usdc"]
    debit_rate = max(Fraction(1), rate)
    minimum = ceil(Fraction(c["floor"]) / min(Fraction(1), rate))
    fixed = c["principal"]

    def ceiling(quantity, lamports):
        return (c["cap"] - quantity * debit_rate) * 1_000 / lamports

    broad_min = ceiling(minimum, 5_050_000)
    broad_size = ceiling(fixed, 5_050_000)
    measured_size = ceiling(fixed, c["both"] + 50_000)
    paid_cap = ceiling(fixed, c["rent"] + c["entry"])
    # Just beyond the broad size ceiling, the whole-unit capacity is fixed - 1.
    # Restoring that last unit by measurement must stay within the nominal target.
    # A minimum raised by rounding may already exceed that target at the USDC rate.
    can_restore = fixed * rate <= c["target"]
    keep_size = min(broad_min, measured_size if can_restore else broad_size)
    return dict(broad_min=broad_min, broad_size=broad_size, measured_size=measured_size,
                paid_cap=paid_cap, keep_size=keep_size)


def tests():
    # Inputs include the independently rounded minimum and expected binding test.
    # The last fixture puts two reserve boundaries exactly on the price grid.
    fixtures = (
        (800_000, 400_000, 600_000, 600_000, 1000, 400_000, 1_500_000, 750_000, 21_000, "broad_min"),
        (800_000, 400_000, 400_000, 400_401, 999, 400_401, 1_500_000, 1_500_000, 50_000, "broad_min"),
        (820_000, 420_000, 820_000, 719_991, 1001, 420_000, 1_521_825, 1_521_825, 50_000, "measured_size"),
        (820_000, 420_000, 620_000, 620_620, 999, 420_421, 1_521_825, 767_350, 21_000, "broad_min"),
        (800_000, 400_000, 800_000, 699_000, 1000, 400_000, 1_550_000, 775_000, 50_000, "measured_size"),
    )
    count = 0
    for cap, floor, target, fixed, rate, minimum, both, rent, fee, binding in fixtures:
        result = evaluate(dict(cap=cap, floor=floor, principal=fixed, target=target,
                               usdc=Fraction(rate, 1000), both=both, rent=rent, entry=fee))
        # Independent integer comparison in thousandths of a microdollar.
        costs = {"broad_min": (minimum, 5_050_000), "broad_size": (fixed, 5_050_000),
                 "measured_size": (fixed, both + 50_000), "paid_cap": (fixed, rent + fee)}
        assert result["keep_size"] == result[binding]
        for key, boundary in result.items():
            assert type(boundary) is Fraction
            quantity, charge = costs[binding if key == "keep_size" else key]
            assert quantity * max(1000, rate) + charge * boundary == 1000 * cap
            grid = boundary * 1_000_000
            before = Fraction(ceil(grid) - 1, 1_000_000)
            after = Fraction(int(grid) + 1, 1_000_000)
            for price, expected in ((before, True), (boundary, True), (after, False)):
                ok = {name: (1000 * cap - units * max(rate, 1000)) * price.denominator
                      >= lamports * price.numerator for name, (units, lamports) in costs.items()}
                ok["keep_size"] = ok["broad_min"] and (
                    ok["broad_size"] or (target * 1000 >= fixed * rate and ok["measured_size"]))
                assert ok[key] is expected, (key, fixed, price)
                count += 1
    return count
