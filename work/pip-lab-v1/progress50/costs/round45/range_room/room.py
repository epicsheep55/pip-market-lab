"""Fixed remaining sales after removing a winner, in Decimal USD.

Fees include commissions and fixed charges. Drag includes adverse price
movement from the model and tick rounding. Each enters exactly once.
No changed orders, replacement sales or reinvestment are assumed.
"""
from decimal import Decimal, localcontext


def classify(gross, net, fees, drag):
    """Report savings to equality. A positive gain requires crossing it."""
    amounts = (gross, net, fees, drag)
    if any(not isinstance(x, Decimal) or not x.is_finite() for x in amounts):
        raise ValueError("Expected four finite Decimal amounts")
    if fees < 0 or drag < 0:
        raise ValueError("Expenses must be nonnegative")
    with localcontext() as ctx:
        # Leave room for exact addition even if the amounts differ in scale.
        ctx.prec = max(40, max(x.adjusted() for x in amounts)
                       - min(x.as_tuple().exponent for x in amounts) + 16)
        expense = fees + drag
        if gross - net != expense:
            raise ValueError("Gross less net must equal fees plus drag")
        if net > 0:
            rescue = "already_positive"
        elif net + fees > 0:
            rescue = "fees_suffice"
        elif gross > 0:
            rescue = "all_only"
        elif gross == 0:
            rescue = "flat_at_zero"
        else:
            rescue = "negative_at_zero"

        required = max(Decimal(0), -net)
        fraction = None
        if expense:
            # Round the exact ratio once, ties to the even 12th decimal.
            units, remainder = divmod(required * 10**12, expense)
            if 2 * remainder > expense or (2 * remainder == expense and units % 2):
                units += 1
            fraction = units.scaleb(-12)
        return dict(rescue=rescue, required_saving=required,
                    retainable_expense=gross if gross >= 0 else None,
                    saving_fraction=fraction)


def tests():
    """Synthetic boundary, double counting and rounding checks."""
    d = Decimal
    cases = (
        # gross, net, fees, drag, label, saving, retainable, fraction
        ("5", "1", "3", "1", "already_positive", "0", "5", "0"),
        ("2", "-1", "2", "1", "fees_suffice", "1", "2", "0.333333333333"),
        ("1", "-1", "1", "1", "all_only", "1", "1", "0.5"),
        ("1", "-2", "1", "2", "all_only", "2", "1", "0.666666666667"),
        ("1", "0", "0", "1", "all_only", "0", "1", "0"),
        ("1", "0", "1", "0", "fees_suffice", "0", "1", "0"),
        ("0", "-4", "3", "1", "flat_at_zero", "4", "0", "1"),
        ("-1", "-4", "2", "1", "negative_at_zero", "4", None, "1.333333333333"),
        ("0", "0", "0", "0", "flat_at_zero", "0", "0", None),
        ("-1", "-1", "0", "0", "negative_at_zero", "1", None, None),
        ("0.000003", "0.000003", "0", "0", "already_positive", "0", "0.000003", None),
        ("1.999999999999", "-0.000000000001", "1", "1", "fees_suffice",
         "0.000000000001", "1.999999999999", "0.000000000000"),
        ("1.999999999997", "-0.000000000003", "1", "1", "fees_suffice",
         "0.000000000003", "1.999999999997", "0.000000000002"),
    )
    for g, n, f, t, label, saving, retained, fraction in cases:
        result = classify(d(g), d(n), d(f), d(t))
        assert result == dict(rescue=label, required_saving=d(saving),
                              retainable_expense=None if retained is None else d(retained),
                              saving_fraction=None if fraction is None else d(fraction))
        if fraction is not None:
            assert result["saving_fraction"].as_tuple().exponent == -12
    # A fee already counted in total drag would claim three units of
    # recoverable expenses when the gross-to-net gap is only two.
    try:
        classify(d(1), d(-1), d(1), d(2))
    except ValueError:
        pass
    else:
        raise AssertionError("Double counted fee accepted")
    return len(cases) + 1
