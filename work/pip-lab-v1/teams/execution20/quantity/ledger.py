"""Offline, synthetic, single-lot inventory reconciliation in raw integer units."""

_FIELDS = {"id", "kind", "requested", "filled"}


def _unknown(reason: str) -> dict:
    return {"status": "unknown", "remaining": None, "sold": None, "reason": reason}


def reconcile(acquired: int, events: list | tuple) -> dict:
    """Check ordered, distinct exit reports for one confirmed long purchase.

    Each fill is an incremental quantity, never a cumulative order snapshot.
    Every event describes a new request against units still held. Neither an
    unresolved event nor a malformed history supports a final balance.
    """
    if type(acquired) is not int or acquired <= 0:
        return _unknown("invalid_acquired")
    if type(events) not in (list, tuple):
        return _unknown("invalid_history")

    seen = set()
    remaining = acquired
    for event in events:
        if type(event) is not dict or event.keys() != _FIELDS:
            return _unknown("invalid_fields")
        event_id = event["id"]
        if type(event_id) is not str or not event_id or event_id.strip() != event_id:
            return _unknown("invalid_id")
        if event_id in seen:
            return _unknown("duplicate_id")
        seen.add(event_id)

        requested, filled = event["requested"], event["filled"]
        if type(requested) is not int or requested <= 0:
            return _unknown("invalid_request")
        if requested > remaining:
            return _unknown("request_exceeds_inventory")
        kind = event["kind"]
        if type(kind) is not str or kind not in ("fill", "refused", "quote", "unknown"):
            return _unknown("invalid_kind")
        if kind == "unknown":
            return _unknown("unresolved_exit" if filled is None else "conflicting_report")
        if type(filled) is not int:
            return _unknown("invalid_filled")
        if kind in ("refused", "quote"):
            if filled != 0:
                return _unknown("conflicting_report")
            continue
        if filled <= 0:
            return _unknown("nonpositive_fill")
        if filled > requested:
            return _unknown("fill_exceeds_request")
        remaining -= filled

    return {
        "status": "open" if remaining else "closed",
        "remaining": remaining,
        "sold": acquired - remaining,
        "reason": "units_remaining" if remaining else "inventory_exhausted",
    }
