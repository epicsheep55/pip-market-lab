def allocate(units_held, basis, sold, minimum, fee):
    """Allocate the remaining entry cost to a sale in integer money units."""
    for name, value in (
        ("units_held", units_held), ("basis", basis), ("sold", sold),
        ("minimum", minimum), ("fee", fee),
    ):
        if value is None and name in ("minimum", "fee"):
            continue
        if type(value) is not int or value < 0:
            raise ValueError(f"{name} must be a nonnegative integer")
    if not 0 < sold <= units_held:
        raise ValueError("sold must be positive and cannot exceed units held")
    if minimum is None or minimum == 0 or fee is None:
        return None

    # The last sale absorbs all rounding left by preceding partial sales.
    consumed = basis * sold // units_held
    cash_credit = minimum - fee
    return units_held - sold, basis - consumed, cash_credit, cash_credit - consumed
