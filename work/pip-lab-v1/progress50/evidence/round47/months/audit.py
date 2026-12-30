"""Cross-stage timing only. Inputs are already projected by separate readers."""
from fractions import Fraction
from math import isfinite


def _seconds(value):
    if type(value) not in (int, float) or value <= 0 or (type(value) is float and not isfinite(value)):
        raise ValueError("Expected a positive finite UTC second")
    # Match the projection's decimal representation, even at a boundary.
    return Fraction(str(value))


def _field(record, name):
    if not isinstance(record, dict) or name not in record:
        raise ValueError("Missing timing evidence")
    return record[name]


def _market_clock(market, name):
    value = _field(market, name)
    if type(value) is not int or not 0 < value < 2**53:
        raise ValueError("Expected a positive safe UTC millisecond")
    return Fraction(value, 1000)


def _leg(screen, receipts, side, review):
    quote = _field(screen, side)
    receipt = _field(receipts, side)
    asked = _seconds(_field(receipt, "requested_at"))
    received = _seconds(_field(receipt, "received_at"))
    if asked != _seconds(_field(quote, "at")):
        raise ValueError("Quote time and request time differ")
    if not 0 <= review - asked <= 60:
        raise ValueError("Quote outside the review window")
    expiry = _field(quote, "expires_at")
    if expiry is not None and _seconds(expiry) <= review:
        raise ValueError("Quote expired by review")
    return asked, received


def validate(market, screen, receipts, review_at):
    """Reject inconsistent clocks. A clean timeline alone cannot approve a pair."""
    scan = _market_clock(market, "at_ms")
    market_time = _market_clock(market, "market_ms")
    migration = _market_clock(market, "migration_ms")
    review = _seconds(review_at)
    if scan != _seconds(_field(screen, "at")) or migration != _seconds(_field(screen, "migration_at")):
        raise ValueError("Discovery and screen clocks differ")
    if review < scan:
        raise ValueError("Review precedes scan")
    for source in (market_time, migration):
        if not (0 <= scan - source <= 90 and 0 <= review - source <= 90):
            raise ValueError("Market or migration proof outside the validity window")
    buy, buy_received = _leg(screen, receipts, "buy", review)
    sale, sale_received = _leg(screen, receipts, "sale", review)
    if not buy <= buy_received <= sale <= sale_received <= scan:
        raise ValueError("Requests and receipts must be ordered by scan time")
    if sale - buy > 12:
        raise ValueError("Sale request more than 12 seconds after buy request")
