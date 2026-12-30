"""Optional aggregate-only evidence. No clock calls, I/O, requests, decisions or retained headers."""
from email.utils import parsedate_to_datetime
import math


def classify(date_values, wall):
    """Evaluate one already available response Date at the supplied UTC sample."""
    if (type(date_values) not in (tuple, list) or len(date_values) != 1
            or type(date_values[0]) is not str or not 1 <= len(date_values[0]) <= 100
            or type(wall) not in (int, float) or not 0 < wall < 253402300800):
        return "unknown"
    try:
        stamp = parsedate_to_datetime(date_values[0])
        if stamp.tzinfo is None:
            return "unknown"
        lead = stamp.timestamp() - wall
        if not math.isfinite(lead):
            return "unknown"
        return "over5" if lead > 5 else "ahead" if lead > 0 else "nonfuture"
    except (ValueError, TypeError, OverflowError, OSError, IndexError):
        return "unknown"


def counts(*, price="unknown", mint="unknown"):
    """Add once per position after both outcomes, never per assigned candidate."""
    a = int(price in ("ahead", "over5"))
    b = int(mint in ("ahead", "over5"))
    return dict(price_date_future=a, mint_date_future=b, either_date_future=max(a,b),
                both_date_future=min(a,b), either_date_over5=int("over5" in (price,mint)),
                price_date_unknown=int(price not in ("ahead", "over5", "nonfuture")),
                mint_date_unknown=int(mint not in ("ahead", "over5", "nonfuture")))
