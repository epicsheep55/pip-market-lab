"""Par-only, integer micro-USDC diagnostic for the 95% proceeds test."""


def measure(principal, fee, back):
    """Use one equal fee per leg. back is the gross minimum or None if unknown."""
    if type(principal) is not int or principal <= 0:
        raise ValueError("principal must be a positive integer")
    if type(fee) is not int or fee < 0:
        raise ValueError("fee must be a nonnegative integer")
    if back is not None and (type(back) is not int or back <= 0):
        raise ValueError("back must be a positive integer or None")
    # 20 * (back - 2*fee) >= 19 * principal. // rounds toward negative infinity.
    threshold = (19 * principal + 19) // 20 + 2 * fee
    return {
        "threshold": threshold,
        "ceiling": None if back is None else (20 * back - 19 * principal) // 40,
        "neutral_gap": principal - threshold,
        "neutral_ceiling": principal // 40,
        "actual_gap": None if back is None else back - threshold,
    }
