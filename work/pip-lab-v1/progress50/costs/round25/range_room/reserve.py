"""Check refund eligibility. The caller maintains the deposit balances."""


def _check_id(value):
    if (type(value) is not str or not 1 <= len(value) <= 64
            or not value.isascii()
            or any(not (c.isalnum() or c in "_-") for c in value)):
        raise ValueError("Invalid buy identifier")


def refund_decision(reserves, buy_id, amount, open_id):
    """Validate all inputs first, then check the requested refund in micro-USDC."""
    if type(reserves) is not dict:
        raise ValueError("Expected a dictionary of remaining deposits")
    _check_id(buy_id)
    if open_id is not None:
        _check_id(open_id)
    for key, remaining in reserves.items():
        _check_id(key)
        if type(remaining) is not int or remaining < 0:
            raise ValueError("Remaining deposits must be nonnegative integers")
    if amount is None:
        return "unknown"
    if type(amount) is not int or amount <= 0:
        raise ValueError("Refund must be a positive integer")
    if buy_id == open_id:
        return "open"
    if buy_id not in reserves:
        return "absent"
    if amount > reserves[buy_id]:
        return "excess"
    return "accepted"
