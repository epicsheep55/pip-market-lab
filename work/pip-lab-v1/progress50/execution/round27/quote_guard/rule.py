"""Compare projected evidence to a review timestamp supplied separately."""
from fractions import Fraction
from math import isfinite


def _seconds(value):
    if type(value) is int and value > 0:
        return Fraction(value)
    if type(value) is float and isfinite(value) and value > 0:
        return Fraction(str(value))
    return None


def check(x, review_at):
    errors = []
    root = x if type(x) is dict else {}
    screen = root.get("screen")
    receipts = root.get("receipts")
    screen = screen if type(screen) is dict else {}
    receipts = receipts if type(receipts) is dict else {}
    review = _seconds(review_at)
    at = _seconds(screen.get("at"))
    migrated = _seconds(screen.get("migration_at"))
    if review is None:
        errors.append("review_time")
    if at is None or (review is not None and at > review):
        errors.append("screen_time")
    if migrated is None or (at is not None and migrated > at):
        errors.append("migration_time")
    elif review is not None and not 0 <= review - migrated <= 90:
        errors.append("migration_age")

    stamps, requests, received = {}, {}, {}
    for side in ("buy", "sale"):
        quote, receipt = screen.get(side), receipts.get(side)
        if type(quote) is not dict:
            errors.append(side + "_missing")
            if receipt is not None:
                errors.append(side + "_orphan_receipt")
            continue
        stamp = _seconds(quote.get("at"))
        if stamp is None or (at is not None and stamp > at):
            errors.append(side + "_time")
        else:
            stamps[side] = stamp
            if review is not None and not 0 <= review - stamp <= 60:
                errors.append(side + "_age")
        if "expires_at" not in quote:
            errors.append(side + "_expiry")
        elif quote["expires_at"] is not None:
            end = _seconds(quote["expires_at"])
            if end is None:
                errors.append(side + "_expiry")
            elif review is not None and end <= review:
                errors.append(side + "_expired")

        if type(receipt) is not dict:
            errors.append(side + "_receipt_missing")
            continue
        request = _seconds(receipt.get("requested_at"))
        arrival = _seconds(receipt.get("received_at"))
        if request is None or request != stamp:
            errors.append(side + "_request_time")
        else:
            requests[side] = request
        if (arrival is None or (request is not None and arrival < request)
                or (at is not None and arrival > at)):
            errors.append(side + "_receipt_time")
        else:
            received[side] = arrival

    if len(stamps) == 2 and not 0 <= stamps["sale"] - stamps["buy"] <= 12:
        errors.append("quote_spacing")
    if "sale" in requests and "buy" in received and requests["sale"] < received["buy"]:
        errors.append("sale_before_buy_receipt")
    return tuple(errors)
