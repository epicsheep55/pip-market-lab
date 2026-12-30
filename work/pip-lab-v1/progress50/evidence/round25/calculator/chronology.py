"""Check the timestamps of one normalized paper record, without reading a clock."""
from collections.abc import Mapping
from datetime import datetime, timedelta
import re


_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _instant(value, field):
    if not isinstance(value, str) or not _UTC.fullmatch(value):
        raise ValueError(f"{field} requires a UTC instant in YYYY-MM-DDTHH:MM:SSZ format")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field} is not a valid date and time") from None


def validate(row, rule, as_of):
    """Raise ValueError on invalid chronology. Missing actions must be explicit None."""
    if not isinstance(row, Mapping) or not all(k in row for k in ("status", "signal", "entry", "exit", "stop_at")):
        raise ValueError("missing normalized row fields")
    if not isinstance(rule, Mapping) or not all(k in rule for k in ("frozen", "start", "hold_seconds")):
        raise ValueError("missing rule timing fields")
    horizon = rule["hold_seconds"]
    if type(horizon) is not int or horizon <= 0:
        raise ValueError("hold_seconds must be a positive integer")
    now = _instant(as_of, "as_of")
    frozen = _instant(rule["frozen"], "frozen")
    start = _instant(rule["start"], "start")
    signal = _instant(row["signal"], "signal")
    if not frozen < start <= signal <= now:
        raise ValueError("freeze before start and record the signal between start and as_of")

    status = row["status"]
    if status == "missed":
        if any(row[k] is not None for k in ("entry", "exit", "stop_at")):
            raise ValueError("a missed entry cannot have a purchase, sale or stop")
        return
    if status not in ("open", "closed"):
        raise ValueError("unknown row status")
    entry = _instant(row["entry"], "entry")
    if not signal < entry <= now:
        raise ValueError("entry must follow the signal and be observed by as_of")
    try:
        due = entry + timedelta(seconds=horizon)
    except OverflowError:
        raise ValueError("scheduled sale outside the supported date range") from None
    if row["stop_at"] is not None:
        stop = _instant(row["stop_at"], "stop_at")
        if not entry <= stop <= min(due, now):
            raise ValueError("stop must be observed within the holding period by as_of")
        due = stop

    # An overdue position stays open until proof of the exact required sale exists.
    if status == "open":
        if row["exit"] is not None:
            raise ValueError("an open entry cannot have a recorded sale")
        return
    sale = _instant(row["exit"], "exit")
    if sale > now or sale != due:
        raise ValueError("sale must match the stop or scheduled instant exactly and be observed by as_of")
