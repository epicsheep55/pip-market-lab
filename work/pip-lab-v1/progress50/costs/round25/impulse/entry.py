def entry_decision(principal, fee, rent, cash):
    """Check a fixed buy in integer micro-USDC, including rent paid up front."""
    values = (principal, fee, rent, cash)
    for value in values:
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("Amounts must be nonnegative integers or None")
    if None in values:
        return "unknown"
    if principal != 500_000:
        return "principal"
    total = principal + fee + rent
    if total > 620_000:
        return "cap"
    if cash < total:
        return "funds"
    return "accepted"
