"""Individual fixed-cap headroom, independent of cash and profit constraints."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction


CAP = Fraction(31, 50)
MICRO = Fraction(1, 1_000_000)


def measure(sales):
    """Use each original all-in debit once. All amount outputs are USD."""
    entries = []
    for sale in sales:
        debit, entry = sale.get("debit"), sale.get("entry")
        if not isinstance(entry, str) or not entry.strip() or not isinstance(debit, str):
            raise ValueError("Expected a sale entry time and a decimal debit")
        try:
            value = Decimal(debit)
        except InvalidOperation:
            raise ValueError("Unresolved purchase debit") from None
        if not value.is_finite() or value <= 0:
            raise ValueError("Expected a finite positive purchase debit")
        # Fees, including any stipulated fixed charge, are already in debit.
        entries.append((CAP - Fraction(value), entry))
    if not entries:
        return dict(total_slack=Fraction(0), minimum=None, median=None, maximum=None,
                    tightest="", below_one=0, below_200=0)

    # Archived UTC strings use the same fixed-width format. The secondary
    # sort picks the earliest entry even when the retained list is reordered.
    entries.sort()
    amounts = [room for room, _ in entries]
    n = len(amounts)
    return dict(total_slack=sum(amounts, Fraction(0)),
                minimum=amounts[0],
                median=(amounts[(n - 1) // 2] + amounts[n // 2]) / 2,
                maximum=amounts[-1], tightest=entries[0][1],
                below_one=sum(room < MICRO for room in amounts),
                below_200=sum(room < 200 * MICRO for room in amounts))


def tests():
    """Synthetic headroom checks with sub-micro precision, ties and equality."""
    def sale(day, debit):
        return dict(entry=f"2025-01-{day:02d}T01:00Z", debit=debit, micro="200")

    empty = measure([])
    assert empty == dict(total_slack=Fraction(0), minimum=None, median=None,
                         maximum=None, tightest="", below_one=0, below_200=0)
    assert type(empty["total_slack"]) is Fraction

    full = measure([sale(1, ".620000")])
    assert full["minimum"] == full["median"] == full["maximum"] == full["total_slack"] == 0
    assert full["below_one"] == full["below_200"] == 1

    one = measure([sale(2, ".619999")])
    assert one["minimum"] == MICRO and one["below_one"] == 0 and one["below_200"] == 1

    two_hundred = measure([sale(3, ".619800")])
    assert two_hundred["minimum"] == 200 * MICRO and two_hundred["below_200"] == 0

    near = measure([sale(4, ".619999999999"), sale(5, ".619800000001")])
    assert near["minimum"] == Fraction(1, 10**12)
    assert near["median"] == 100 * MICRO and near["maximum"] == Fraction(199_999_999, 10**12)
    assert near["below_one"] == 1 and near["below_200"] == 2

    tied = [sale(7, ".6199995"), sale(8, ".619700"), sale(6, ".6199995")]
    original = [row.copy() for row in tied]
    result = measure(tied)
    assert result["tightest"] == "2025-01-06T01:00Z"
    assert result["median"] == result["minimum"] == MICRO / 2
    assert result["maximum"] == 300 * MICRO and result["total_slack"] == 301 * MICRO
    assert result["below_one"] == result["below_200"] == 2 and tied == original

    # The same aggregate could cover two 200-micro charges, but a uniform
    # charge fails at the first purchase. Entries cannot pool spare capacity.
    uneven = measure([sale(1, ".619999"), sale(2, ".619601")])
    level = measure([sale(1, ".619800"), sale(2, ".619800")])
    assert uneven["total_slack"] == level["total_slack"] == 400 * MICRO
    assert uneven["median"] == level["median"] == 200 * MICRO
    assert uneven["minimum"] == MICRO < level["minimum"] == 200 * MICRO
    assert uneven["below_200"] == 1 and level["below_200"] == 0

    invalid = (dict(entry="2025-01-01T01:00Z"), sale(1, ""), sale(1, "NaN"),
               sale(1, "Infinity"), sale(1, "0"), sale(1, "-1"), dict(debit=".61"))
    for item in invalid:
        try:
            measure([sale(1, ".619999"), item])
        except ValueError:
            continue
        raise AssertionError("Accepted an unresolved input")
    return 7 + len(invalid)
