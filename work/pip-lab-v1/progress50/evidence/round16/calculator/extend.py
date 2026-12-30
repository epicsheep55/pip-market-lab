"""Independent exit. All times are integer hourly indexes. The closing hour is exclusive."""
from decimal import Decimal as D
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "calculator"))
import calculate as c
from calculate import Bar


def get_bar(tape, h):
    try:
        return tape[h]
    except (KeyError, IndexError):
        return None


def quote(rule, units, reference, fixed):
    if reference is None or not reference.is_finite() or reference <= 0:
        return None
    price = c.offer(rule, reference)
    if not c.valid(rule, units, price):
        return None
    return price, units * price * D(".999") - fixed


def follow(tape, rule, entry, end, units, buy, debit, fixed):
    """Buy once. Use only information already observable before each proposed extension."""
    attempts = []
    level = D(".85") * buy
    hurdle = debit

    def failed(hour):
        return dict(exit=None, reason="unresolved", sell=None, credit=None, missing=hour, attempts=attempts)

    def close(hour, reason, reference):
        fill = quote(rule, units, reference, fixed)
        if fill is None:
            return failed(hour)
        sell, credit = fill
        return dict(exit=hour, reason=reason, sell=sell, credit=credit, missing=None, attempts=attempts)

    scheduled = entry + 24
    if scheduled >= end:
        return failed(scheduled)
    h = entry
    while True:
        # At S-1 the quote is already known, but the new hour's low remains unknown.
        if h == scheduled - 1:
            prior = get_bar(tape, h - 1)
            value = quote(rule, units, prior.close, fixed) if prior is not None else None
            estimate = value[1] if value is not None else None
            room = scheduled + 24 < end
            approved = estimate is not None and estimate > hurdle and room
            attempt = dict(scheduled=scheduled, quote_hour=h-1, estimate=estimate, hurdle=hurdle,
                           approved=approved, extended=False, overridden=False, room=room)
            attempts.append(attempt)
            if estimate is None:
                return failed(h - 1)
        bar = get_bar(tape, h)
        if bar is None or bar.opening is None or not bar.opening.is_finite() or bar.opening <= 0:
            return failed(h)
        if h == scheduled:
            return close(h, "time", bar.opening)
        if bar.low is None or not bar.low.is_finite() or bar.low <= 0:
            return failed(h)
        if bar.low <= level:
            if h == scheduled - 1:
                attempt["overridden"] = attempt["approved"]
            return close(h, "stop", min(bar.opening, level))
        if h == scheduled - 1 and attempt["approved"]:
            attempt["extended"] = True
            hurdle = attempt["estimate"]
            scheduled += 24
        h += 1
