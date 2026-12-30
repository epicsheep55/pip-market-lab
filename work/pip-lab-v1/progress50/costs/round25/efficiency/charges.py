"""Add only fees outside the quoted amount, in integer millionths of USDC."""


def _amount(value):
    if type(value) is not int or value < 0:
        raise ValueError("amount must be a nonnegative integer")
    return value


def _charge(item):
    if item is None:
        return None
    if type(item) is not dict:
        return _amount(item)
    if not {"units", "denomination"} <= set(item) <= {
        "units", "denomination", "included", "micro_usdc"
    }:
        raise ValueError("invalid fee item fields")
    units = _amount(item["units"])
    denomination = item["denomination"]
    if type(denomination) is not str or denomination not in ("lamports", "micro_usdc"):
        raise ValueError("invalid fee denomination")
    included = item.get("included")
    if included is not None and type(included) is not bool:
        raise ValueError("included must be a boolean or unknown")
    cash = item.get("micro_usdc")
    if cash is not None:
        _amount(cash)
        if (units == 0) != (cash == 0):
            raise ValueError("fee units and cash value disagree about zero")
        if denomination == "micro_usdc" and units != cash:
            raise ValueError("micro-USDC amount disagrees with its units")
    if included is None:
        return None
    if included or units == 0:
        return 0
    return cash


def total(fees):
    """Return an additional cost, or None if any required cost is unknown."""
    if fees is None:
        return None
    required = ("network", "priority", "setup", "other")
    if type(fees) is not dict or set(fees).difference(required):
        raise ValueError("invalid fee breakdown")
    # Validate all entries even when another component is unknown.
    charges = [_charge(fees.get(key)) for key in required]
    return None if None in charges else sum(charges)
