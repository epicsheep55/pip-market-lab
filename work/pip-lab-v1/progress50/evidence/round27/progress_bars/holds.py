"""Explain one synthetic sale and deposit after receipt and cost validation.

The caller validates source and review references. The explanation neither
credits cash nor changes a trade count. Dates are inclusive UTC seconds.
"""
from datetime import datetime
import re


def _time(value):
    if type(value) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("Expected a UTC time in whole seconds")
    return datetime.fromisoformat(value)


def _state(held, refund_state, reason, late=False):
    return dict(held=held, refund_state=refund_state, reason=reason, late=late)


def explain(row, claims, refunds, reserved, as_of):
    """Classify a single funded row, keeping any late recovery visible."""
    now = _time(as_of)
    if type(row) is not dict or row.get("status") not in ("open", "closed"):
        raise ValueError("Expected one funded row")
    if type(row.get("id")) is not str or not row["id"].strip():
        raise ValueError("Missing purchase identifier")
    if type(claims) is not list or len(claims) > 1 or type(refunds) is not list:
        raise ValueError("Expected at most one deposit claim and a list of refunds")
    if type(reserved) is not int or reserved < 0:
        raise ValueError("Invalid outstanding deposit")
    deposit, due = 0, None
    if claims:
        claim = claims[0]
        if (type(claim) is not dict or claim.get("trade_id") != row["id"]
                or "due_at" not in claim):
            raise ValueError("Missing or mismatched deposit claim")
        deposit = claim.get("refundable_setup")
        if type(deposit) is not int or deposit <= 0:
            raise ValueError("Only a positive refundable deposit requires a claim")
        if claim["due_at"] is not None:
            due = _time(claim["due_at"])

    if row["status"] == "open":
        if row.get("exit") is not None or refunds or due is not None or reserved != deposit:
            raise ValueError("An open sale cannot release or date a deposit")
        return _state(True, "open_sale", "No sale is verified. The purchase debit remains open.")

    sale = _time(row.get("exit"))
    if sale > now or (due is not None and due < sale):
        raise ValueError("Invalid sale or deposit due time")
    last, returned = sale, 0
    for event in refunds:
        if type(event) is not dict or event.get("trade_id") != row["id"]:
            raise ValueError("Refund belongs to a different purchase")
        at = _time(event.get("at"))
        amount = event.get("amount")
        if not last <= at <= now or type(amount) is not int or amount <= 0:
            raise ValueError("Invalid refund time or amount")
        last, returned = at, returned + amount
    if returned + reserved != deposit:
        raise ValueError("Documented refunds and remaining reserve must match the deposit")
    if not deposit:
        return _state(False, "not_required", "No refundable deposit was required.")
    if not reserved:
        # Judge payment against the actual final release, never the reporting date.
        if due is not None and last > due:
            return _state(False, "paid_late", "The full deposit came back after its due time.", True)
        return _state(False, "complete", "The deposit was returned in full.")
    late = due is not None and now > due
    if returned:
        timing = ("The balance is overdue." if late else
                  "No due time is recorded." if due is None else "The due time has not passed.")
        return _state(True, "partial", "Part of the deposit remains unpaid. " + timing, late)
    if due is None:
        return _state(True, "undated", "No refund or expected return time is documented.")
    if late:
        return _state(True, "overdue", "The due time passed without a documented refund.", True)
    return _state(True, "pending", "No refund is documented and the due time has not passed.")
