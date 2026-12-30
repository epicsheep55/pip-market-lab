import re


def validate(events):
    """Check event shape, unique IDs and nondecreasing UTC seconds in input order."""
    if type(events) is not list:
        raise ValueError("events must be a list")
    seen = set()
    previous = -1
    for event in events:
        if type(event) is not dict:
            raise ValueError("event must be a dictionary")
        identifier = event.get("id")
        if type(identifier) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", identifier):
            raise ValueError("invalid event id")
        if identifier in seen:
            raise ValueError("duplicate event id")
        at = event.get("at")
        if type(at) is not int or at < 0:
            raise ValueError("invalid UTC seconds")
        if at < previous:
            raise ValueError("decreasing UTC seconds")
        kind = event.get("kind")
        if type(kind) is not str or kind not in ("buy", "sell", "missing", "failed", "refund"):
            raise ValueError("unknown event kind")
        seen.add(identifier)
        previous = at
    return None
