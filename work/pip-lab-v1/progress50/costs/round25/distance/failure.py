def failed_decision(side, asset, open_asset, fee, cash):
    """Classify a failed attempt without changing balances or positions."""
    if type(side) is not str or side not in ("buy", "sell"):
        raise ValueError("invalid side")
    for label, symbol in (("asset", asset), ("open_asset", open_asset)):
        if label == "open_asset" and symbol is None:
            continue
        if (type(symbol) is not str or not 1 <= len(symbol) <= 16
                or not all("A" <= c <= "Z" or "0" <= c <= "9" for c in symbol)):
            raise ValueError("invalid " + label)
    if type(cash) is not int or cash < 0:
        raise ValueError("invalid cash")
    if fee is None:
        return "unknown"
    if type(fee) is not int or fee < 0:
        raise ValueError("invalid fee")
    if side == "buy" and open_asset is not None:
        return "busy"
    if side == "sell":
        if open_asset is None:
            return "absent"
        if open_asset != asset:
            return "mismatch"
    if fee > cash:
        return "funds"
    return "charged"
