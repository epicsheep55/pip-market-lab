"""One synthetic refund must refer to one distinct, reviewed sale.

Digest checks establish internal consistency only. They do not authenticate
the original source or the reviewer. No balances or timestamps are evaluated.
"""
import re

from common import digest
from contract import REFUND_FIELDS


_ROW_REFS = ("signal_ref", "entry_ref", "exit_ref", "costs_ref", "review_ref")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _reference(value):
    _require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value),
             "Invalid evidence reference")
    return value


def _reserve_id(value, used):
    _require(type(value) is str and value.strip(), "Missing identifier")
    _require(value not in used, "Repeated identifier")
    used.add(value)


def _reserve_ref(value, used):
    _require(_reference(value) not in used, "Repeated evidence")
    used.add(value)


def _check(case, refunds):
    _require(type(case) is dict and type(refunds) is list, "Expected case and refund list")
    _require(case["history"] == [], "Earlier tests excluded from this demonstration")
    rows, rule = case["rows"], case["rule"]
    _require(type(rows) is list and len(rows) == 1 and type(rows[0]) is dict,
             "One funded lot required")
    row = rows[0]
    _require(row["status"] in ("open", "closed"), "No funded lot")
    _require(type(rule) is dict and row["rule"] == rule["hash"] ==
             digest({k: v for k, v in rule.items() if k != "hash"}), "Changed rule")
    ids, refs = set(), set()
    _reserve_id(row["id"], ids)
    for name in _ROW_REFS:
        if row[name] is not None:
            _reserve_ref(row[name], refs)
    # An earlier source for a fee or deposit is not a new return receipt.
    for receipt in case["receipts"].values():
        for item in receipt.get("items", {}).values():
            refs.add(_reference(item["source"]))
    if refunds:
        _require(row["status"] == "closed" and row["exit_ref"] and row["review_ref"],
                 "Refund requires a reviewed sale")

    for refund in refunds:
        _require(type(refund) is dict and refund.keys() == REFUND_FIELDS,
                 "Unexpected refund fields")
        _reserve_id(refund["id"], ids)
        _require(refund["trade_id"] == row["id"], "Refund on another lot")
        _require(refund["rule"] == row["rule"], "Refund under another rule")
        _reserve_ref(refund["source_ref"], refs)
        _reserve_ref(refund["review_ref"], refs)
        event = {k: v for k, v in refund.items() if k not in ("source_ref", "review_ref")}
        expected = digest(dict(source=refund["source_ref"], event=event, sale=row["review_ref"]))
        _require(expected == refund["review_ref"], "Refund review does not match event and sale")


def validate(case, refunds):
    """Check identifiers and refund bindings for a normalized round25 case."""
    try:
        _check(case, refunds)
    except (KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed refund evidence") from exc
