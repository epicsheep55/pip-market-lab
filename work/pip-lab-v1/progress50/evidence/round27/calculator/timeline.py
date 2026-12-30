"""Validate dated paper refund records without consulting a clock or a ledger."""
from collections.abc import Mapping
from datetime import datetime
import re


_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _instant(value, field):
    if not isinstance(value, str) or not _UTC.fullmatch(value):
        raise ValueError(f"{field} requires UTC seconds in YYYY-MM-DDTHH:MM:SSZ format")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field} is not a valid calendar instant") from None


def validate(rows, refunds, as_of):
    """Check one funded row and its ordered releases. Buy and sale occupy indexes 0 and 1."""
    cutoff = _instant(as_of, "as_of")
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], Mapping):
        raise ValueError("expected one funded trade row")
    if not isinstance(refunds, list):
        raise ValueError("expected an ordered refund list")
    row = rows[0]
    trade = row.get("id")
    if not isinstance(trade, str) or not trade:
        raise ValueError("missing trade id")
    if row.get("status") == "open" and not refunds and row.get("exit") is None:
        return
    if row.get("status") != "closed":
        raise ValueError("a refund requires a closed trade")
    previous = _instant(row.get("exit"), "exit")
    if previous > cutoff:
        raise ValueError("sale after as_of")

    # Do not sort. An out-of-order event or sequence gap must stay visible.
    for index, event in enumerate(refunds, start=2):
        if not isinstance(event, Mapping) or event.get("trade_id") != trade:
            raise ValueError("refund must reference the funded trade")
        sequence = event.get("sequence")
        if type(sequence) is not int or sequence != index:
            raise ValueError("refund sequence must continue from the sale index")
        at = _instant(event.get("at"), "refund at")
        if not previous <= at <= cutoff:
            raise ValueError("refund must follow the sale and prior refunds by as_of")
        previous = at
