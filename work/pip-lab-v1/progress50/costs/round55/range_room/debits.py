"""Necessary funding bound for original purchases, with failures paid upfront.

Each debit already includes the recorded buy charges. Earlier settlements
include all sale charges. A surviving debit says nothing about close sizing.
"""
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction


def _amount(row, key):
    raw = row.get(key)
    if not isinstance(raw, str):
        raise ValueError("Missing " + key)
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        raise ValueError("Invalid " + key) from None
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Expected positive finite " + key)
    return amount


def bound(sales, fee_micro):
    """Return the inclusive bound and first chronologically infeasible entry."""
    if type(fee_micro) is not int or fee_micro <= 0:
        raise ValueError("A positive whole-millionth failure fee is required")
    if not sales:
        raise ValueError("No purchase defines a finite entry bound")

    # Use each original pre-entry balance, never its own later settlement.
    # N fees reduce every such balance by the same total, not N per purchase.
    cap = Decimal(".62")
    prior = Decimal(8)
    original = []
    for row in sales:
        entry = row.get("entry")
        if not isinstance(entry, str) or not entry or (original and entry <= original[-1][0]):
            raise ValueError("Expected distinct chronological UTC entries")
        debit = _amount(row, "debit")
        if debit > cap:
            raise ValueError("Original debit already exceeds 62 cents")
        original.append((entry, prior, debit))
        prior = _amount(row, "settled")

    with localcontext() as ctx:
        # Exact subtraction even when a decimal tail lies below one micro-unit.
        money = [amount for _, balance, debit in original for amount in (balance, debit)]
        ctx.prec = max(40, max(x.adjusted() for x in money)
                       - min(x.as_tuple().exponent for x in money) + 5)
        slack, tight = min((balance - 10 * debit, entry)
                           for entry, balance, debit in original)
        if slack < 0:
            raise ValueError("Original debit already exceeds ten percent")

    fee = Fraction(fee_micro, 1_000_000)
    limit = Fraction(slack) // fee

    def first_failure(count):
        burden = count * fee
        for entry, balance, debit in original:
            if Fraction(debit) > min(Fraction(62, 100), (Fraction(balance) - burden) / 10):
                return entry
        return ""

    first = first_failure(limit + 1)
    if first_failure(limit) or not first:
        raise AssertionError("Adjacent-count checks contradict the closed-form bound")
    return dict(debit_max=limit, debit_first=first, debit_slack=slack, debit_tight=tight)


def tests():
    """Use invented dollar strings and decision-independent UTC ordering."""
    def row(day, debit, settled):
        return dict(entry=f"2025-01-{day:02d}T01:00Z", debit=debit, settled=settled)

    full = [row(1, ".62", "7.5")]
    # At equality the remaining $6.20 still covers a 62-cent debit.
    for fee, count in ((600, 3000), (30_000, 60)):
        assert bound(full, fee) == dict(debit_max=count, debit_first=full[0]["entry"],
                                         debit_tight=full[0]["entry"], debit_slack=Decimal("1.8"))

    # The second and third entries tie at 1.801. The first has 1.805,
    # also below the next total of 1.83, so it must halt first.
    tied = [row(1, ".6195", "7.99"), row(2, ".6189", "7.97"), row(3, ".6169", "8.2")]
    assert bound(tied, 30_000) == dict(debit_max=60, debit_first=tied[0]["entry"],
                                       debit_tight=tied[1]["entry"], debit_slack=Decimal("1.801"))
    # A smaller increment makes the second entry the first failure.
    assert bound(tied, 600) == dict(debit_max=3001, debit_first=tied[1]["entry"],
                                    debit_tight=tied[1]["entry"], debit_slack=Decimal("1.801"))

    # A tiny shortfall below exact equality cannot be rounded away.
    short = [row(1, ".62", "7." + "9" * 45), row(2, ".62", "8")]
    assert bound(short, 600)["debit_max"] == 2999
    assert bound(short, 600)["debit_first"] == short[1]["entry"]

    # Exactly enough to fund all original purchases and no additional fee.
    zero = [row(k + 1, ".62", v) for k, v in enumerate(("7.5", "7", "6.5", "6.2", "6.1"))]
    assert bound(zero, 600) == dict(debit_max=0, debit_first=zero[-1]["entry"],
                                   debit_tight=zero[-1]["entry"], debit_slack=Decimal(0))

    invalid = (
        ([], 600), (full, 0), (full, True), (full, -1),
        ([row(1, ".62000001", "8")], 600),
        (zero[:-1] + [row(5, ".62", "6.19"), row(6, ".62", "6")], 600),
        ([row(1, "NaN", "8")], 600), ([row(1, ".62", "")], 600),
        (list(reversed(tied)), 600), (full + full, 600),
    )
    for records, fee in invalid:
        try:
            bound(records, fee)
        except ValueError:
            continue
        raise AssertionError("Invalid synthetic funding input accepted")
    return 6 + len(invalid)
