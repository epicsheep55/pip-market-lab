"""Temporal consistency of an invented pair only. Never grants evidence credit."""
from fractions import Fraction
from math import isfinite


def _seconds(value):
    if type(value) is int and value > 0:
        return Fraction(value)
    if type(value) is float and isfinite(value) and value > 0:
        return Fraction(str(value))
    raise ValueError("Missing or invalid clock")


def valid(case):
    """Check request, receipt, selected-scan and external-review clocks."""
    try:
        if type(case) is not dict or case["mode"] != "fictional":
            return False
        market, pair = case["market"], case["pair"]
        rows, index = market["rows"], market["selected"]
        if type(rows) is not list or type(index) is not int or not 0 <= index < len(rows):
            return False
        row = rows[index]
        if any(type(i) is not int or i != index for i in (row["i"], pair["scan_i"])):
            return False
        scan, review = _seconds(row["scan"]), _seconds(case["review"])
        times = []
        for leg in (pair["buy"], pair["sale"]):
            request, receipt = _seconds(leg["request"]), _seconds(leg["received"])
            if not 0 <= review - request <= 60:
                return False
            if leg["expiry"] is not None and _seconds(leg["expiry"]) <= review:
                return False
            times.extend((request, receipt))
        buy, buy_received, sale, sale_received = times
        return buy <= buy_received <= sale <= sale_received <= scan <= review and sale - buy <= 12
    except (KeyError, TypeError, ValueError, IndexError):
        return False
