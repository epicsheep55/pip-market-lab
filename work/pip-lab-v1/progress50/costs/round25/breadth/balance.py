def reconcile(cash, reserved, basis, net, bought, proceeds, fees):
    """Check both account identities in integer micro-USDC after an event."""
    unsigned = (cash, reserved, basis, bought, proceeds, fees)
    if type(net) is not int or any(type(value) is not int for value in unsigned):
        raise ValueError("all amounts must be exact integers in micro-USDC")
    if any(value < 0 for value in unsigned):
        raise ValueError("only net can be negative")
    funds = cash + reserved
    if funds + basis != 8_000_000 + net:
        raise ValueError("cash, reserves and open basis disagree with net")
    if funds != 8_000_000 - bought + proceeds - fees:
        raise ValueError("cash and reserves disagree with cumulative flows")
    return True
