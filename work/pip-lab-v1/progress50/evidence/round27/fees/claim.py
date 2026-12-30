"""Check the refundable setup claim for one funded test lot. No cash calculation."""
from datetime import datetime
from contract import CLAIM_FIELDS
from fees import proof


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _utc(value):
    """Canonical calendar instant in UTC, with whole seconds and a trailing Z."""
    _require(type(value) is str and len(value) == 20 and value.endswith("Z"), "Expected UTC second")
    stamp = datetime.fromisoformat(value)
    _require(stamp.isoformat(timespec="seconds").replace("+00:00", "Z") == value,
             "Noncanonical UTC second")
    return stamp


def _deposit(row, receipts):
    _require(type(row) is dict and row.get("status") in ("closed", "open"), "Funded lot required")
    proof.validate(row, receipts)
    item = receipts[row["costs_ref"]]["items"]["refundable_setup"]
    amount = item["amount"]
    _require(type(amount) is int and amount >= 0, "Unknown refundable setup amount")
    return amount


def validate(row, receipts, claims):
    """Return the proven refundable deposit, irrespective of any later releases."""
    amount = _deposit(row, receipts)
    _require(type(claims) is list and len(claims) == (1 if amount else 0),
             "Exactly one claim per positive deposit, none for zero")
    if amount == 0:
        return 0
    claim = claims[0]
    _require(type(claim) is dict and set(claim) == CLAIM_FIELDS, "Invalid deposit claim fields")
    trade = claim["trade_id"]
    _require(type(trade) is str and trade.strip() and trade == row["id"], "Different or unknown lot")
    _require(type(claim["refundable_setup"]) is int and claim["refundable_setup"] == amount,
             "Claim must match the full original deposit")
    due = claim["due_at"]
    if due is not None:
        _require(row["status"] == "closed", "No due date on an open lot")
        _require(_utc(due) >= _utc(row["exit"]), "Refund due before sale")
    return amount
