"""Describe initially blocked records for one coin in one feed and fee group."""
from decimal import Decimal, localcontext


def describe(records):
    """Use finite lot requirements only for ranks. Ties use the earliest UTC epoch."""
    blocked = [r for r in records if not r["fit62"]]
    finite = [r for r in blocked if r["minimum"] is not None]
    if any((r["minimum"] is None) != (r["first_cent"] is None) for r in blocked):
        raise ValueError("A missing lot must have both minimum and cap absent")
    cents = sorted(r["first_cent"] for r in finite)
    minimum = min(finite, key=lambda r: (r["minimum"], r["decision"]), default=None)
    cap = Decimal("0.82")
    larger = [r for r in finite if r["minimum"] > cap]
    closest = min(larger, key=lambda r: (r["minimum"], r["decision"]), default=None)
    gap = None
    if closest is not None:
        value = closest["minimum"]
        with localcontext() as ctx:
            # Preserve the original scale even when the caller uses low precision.
            ctx.prec = max(ctx.prec, value.adjusted() + 2 + max(2, -value.as_tuple().exponent))
            gap = value - cap

    return dict(
        blocked=len(blocked), finite=len(finite), no_lot=len(blocked) - len(finite),
        minimum=minimum["minimum"] if minimum else None,
        minimum_epoch=minimum["decision"] if minimum else None,
        first_cent=cents[0] if cents else None,
        first_cent_epoch=min((r["decision"] for r in finite if r["first_cent"] == cents[0]),
                             default=None),
        # Nearest rank ceil(n/2) uses the smaller middle observation when n is even.
        median_cent=cents[(len(cents) - 1) // 2] if cents else None,
        largest_cent=cents[-1] if cents else None,
        beyond82=len(larger), min_gap82=gap,
        min_gap82_epoch=closest["decision"] if closest else None,
        first_fit80_epoch=min((r["decision"] for r in blocked if r["fit80"]), default=None),
        first_only82_epoch=min((r["decision"] for r in blocked if r["fit82"] and not r["fit80"]),
                               default=None),
    )


def tests():
    """Count synthetic sample summaries. Inputs need not be time ordered."""
    def row(epoch, minimum, first, fit80=False, fit82=False, fit62=False):
        return dict(decision=epoch, symbol="TEST", nominated=True, gross=None,
                    minimum=None if minimum is None else Decimal(minimum),
                    first_cent=first, fit62=fit62, fit80=fit80, fit82=fit82)

    allowed = row(1, "0.62", 62, True, True, True)
    absent = row(2, None, None)
    tied_later = row(40, "0.7901", 80, True, True)
    tied_first = row(30, "0.7901", 80, True, True)
    rounded_first = row(10, "0.7999", 80, True, True)
    exact_limit = row(12, "0.82", 82, False, True)
    above = row(17, "0.8200001", 83)
    above_earlier = row(14, "0.8200001", 83)
    expensive = row(20, "1.004", 101)
    cases = (
        ([], dict(blocked=0, no_lot=0, finite=0)),
        ([allowed], dict(blocked=0, no_lot=0, finite=0)),
        ([absent, allowed], dict(blocked=1, no_lot=1, finite=0, beyond82=0)),
        ([tied_later, tied_first, rounded_first],
         dict(minimum=Decimal("0.7901"), first_cent=80, minimum_epoch=30,
              first_cent_epoch=10, first_fit80_epoch=10, first_only82_epoch=None)),
        ([expensive, absent, allowed, tied_later, exact_limit, above],
         dict(blocked=5, no_lot=1, finite=4, median_cent=82, largest_cent=101,
              beyond82=2, min_gap82=Decimal("0.0000001"), min_gap82_epoch=17,
              first_fit80_epoch=40, first_only82_epoch=12)),
        ([exact_limit], dict(median_cent=82, largest_cent=82, min_gap82=None,
                             beyond82=0, first_fit80_epoch=None, first_only82_epoch=12)),
        ([above, expensive, above_earlier], dict(median_cent=83, largest_cent=101,
                                                min_gap82_epoch=14, minimum_epoch=14)),
        # A finite lot can be cheaper than the largest-policy order. Use the
        # supplied acceptance flags, never infer them from the minimum alone.
        ([row(9, "0.61", 61, True, False), exact_limit],
         dict(blocked=2, first_fit80_epoch=9, first_only82_epoch=12, beyond82=0,
              median_cent=61, min_gap82=None)),
        ([row(3, "0.8200000000000000000000000000001", 83)],
         dict(min_gap82=Decimal("1e-31"), first_cent=83, min_gap82_epoch=3)),
    )
    for i, (records, expected) in enumerate(cases):
        original = [item.copy() for item in records]
        result = describe(records)
        assert original == records, i
        for key, value in expected.items():
            assert result[key] == value and type(result[key]) is type(value), (i, key)
        if not result["finite"]:
            assert all(result[k] is None for k in ("minimum", "minimum_epoch", "first_cent",
                       "first_cent_epoch", "median_cent", "largest_cent", "min_gap82",
                       "min_gap82_epoch", "first_fit80_epoch", "first_only82_epoch")), i
    return len(cases)
