"""Compare two synthetic evidence submissions. This does not verify their economics.

The reviewer must retain the original receipt independently. Its checksum catches
accidental edits, but cannot authenticate a replacement receipt.
"""
from datetime import datetime
import re

from common import digest


_BASE = {"rule": "Frozen rule", "row": "Purchase or sale record",
         "claims": "Deposit claim or due date", "proofs": "Underlying proof",
         "context": "Original case settings"}
_CONTEXT = ("history", "reviews", "market", "candidate_rule", "challenges")
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_HASH = re.compile(r"[0-9a-f]{64}")
_BAD = (KeyError, IndexError, TypeError, ValueError, OverflowError, RecursionError)


def _time(value):
    if type(value) is not str or not _STAMP.fullmatch(value):
        raise ValueError("Expected a UTC second")
    datetime.fromisoformat(value)
    return value  # Canonical UTC strings sort chronologically.


def _base(envelope):
    case = envelope["case"]
    rows, claims = case["rows"], envelope["claims"]
    if (type(rows) is not list or len(rows) != 1 or type(rows[0]) is not dict
            or type(case["rule"]) is not dict or type(case["receipts"]) is not dict
            or type(claims) is not list or type(envelope["refunds"]) is not list):
        raise ValueError("Expected a single funded row and its evidence")
    return dict(as_of=_time(case["as_of"]), rule=digest(case["rule"]), row=digest(rows[0]),
                claims=digest(claims), proofs=digest(case["receipts"]),
                context=digest({k: case[k] for k in _CONTEXT if k in case}))


def _event(refund, sequence, last, report):
    at = _time(refund["at"])
    if type(refund["sequence"]) is not int or refund["sequence"] != sequence:
        raise ValueError("Refund sequence changed")
    if last is not None and at < last:
        raise ValueError("Refund order changed")
    if at > report:
        raise ValueError("Refund occurs after the report")
    return at, digest(refund)


def snapshot(envelope):
    """Fingerprint an externally validated case without retaining mutable input."""
    try:
        receipt = _base(envelope)
        receipt["refunds"] = []
        last = None
        for n, refund in enumerate(envelope["refunds"], 2):
            last, event_hash = _event(refund, n, last, receipt["as_of"])
            receipt["refunds"].append(event_hash)
        receipt["digest"] = digest(receipt)
        return receipt
    except _BAD as exc:
        raise ValueError("Cannot snapshot malformed evidence") from exc


def _intact(previous):
    if type(previous) is not dict or set(previous) != set(_BASE) | {"refunds", "as_of", "digest"}:
        return False
    _time(previous["as_of"])
    if type(previous["refunds"]) is not list:
        return False
    hashes = [previous[k] for k in _BASE] + previous["refunds"]
    return (all(type(h) is str and _HASH.fullmatch(h) for h in hashes)
            and previous["digest"] == digest({k: v for k, v in previous.items() if k != "digest"}))


def _result(status, first, reason):
    return dict(status=status, first_changed=first, reason=reason)


def compare(previous_receipt, envelope):
    """Return the first affected refund sequence (2+), 0 for base, None for no event."""
    previous = previous_receipt
    try:
        if not _intact(previous):
            return _result("review_required", 0, "Previous receipt failed its integrity check")
        current = _base(envelope)
    except _BAD:
        return _result("review_required", 0, "Missing or malformed receipt or case")
    for key, name in _BASE.items():
        if current[key] != previous[key]:
            return _result("review_required", 0, name + " changed. Recheck the whole case.")
    if current["as_of"] < previous["as_of"]:
        return _result("review_required", 0, "Report time moved backwards")

    old, new = previous["refunds"], envelope["refunds"]
    last = None
    for n, refund in enumerate(new, 2):
        try:
            last, event_hash = _event(refund, n, last, current["as_of"])
        except _BAD:
            return _result("review_required", n, "Invalid refund sequence, time or content")
        if n - 2 < len(old):
            if event_hash != old[n - 2]:
                return _result("review_required", n, "Reviewed refund changed or moved")
        elif last <= previous["as_of"]:
            return _result("review_required", n, "New refund falls within the previous report")
    if len(new) < len(old):
        return _result("review_required", len(new) + 2, "Reviewed refund removed")
    if len(new) > len(old):
        return _result("advanced", len(old) + 2, "Later refunds appended to unchanged evidence")
    if current["as_of"] > previous["as_of"]:
        return _result("advanced", None, "Only the report time advanced")
    return _result("same", None, "No evidence changed")
