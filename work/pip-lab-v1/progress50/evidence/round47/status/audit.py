"""Synthetic linkage only. A matching digest proves no origin or independent action.

Work on already decoded JSON. Upstream readers check source bytes, market choice,
quote and fee semantics. No permissions, eligibility decisions or counts here.
"""
from hashlib import sha256
import json
import math
import unicodedata


_FIELDS = {"rows", "selected", "handoff", "fee_packet", "review_at", "summary"}


def _json_types(value):
    """Avoid JSON coercion of integer keys, tuples, signed zero and bad text."""
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("text keys required")
            _json_types(key)
            _json_types(item)
    elif type(value) is list:
        for item in value:
            _json_types(item)
    elif type(value) is str:
        value.encode("utf-8")
        if not unicodedata.is_normalized("NFC", value):
            raise ValueError("noncanonical text")
    elif type(value) is float:
        if not math.isfinite(value) or (value == 0 and math.copysign(1, value) < 0):
            raise ValueError("noncanonical number")
    elif type(value) not in (int, bool, type(None)):
        raise ValueError("expected decoded JSON")


def _packed(value):
    try:
        _json_types(value)
        return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                          allow_nan=False).encode("ascii")
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError("invalid synthetic review data") from None


def _ref(value):
    return sha256(_packed(value)).hexdigest()


def example(body):
    """Return a reproducible test section. Anyone with the inputs can recreate it."""
    if type(body) is not dict or body.keys() != _FIELDS:
        raise ValueError("unexpected review body fields")
    rows, selected = body["rows"], body["selected"]
    if type(rows) is not list or type(selected) is not int or selected < 0:
        raise ValueError("invalid selection")
    identities = {}
    for row in rows:
        if type(row) is not dict or type(row.get("i")) is not int or row["i"] < 0 or row["i"] in identities:
            raise ValueError("invalid or duplicate row index")
        identities[row["i"]] = row
    if selected not in identities:
        raise ValueError("missing selected market")
    if type(body["review_at"]) is not int or body["review_at"] < 0:
        raise ValueError("invalid review second")
    return dict(synthetic=True,
                roles=dict(market="selection", pair="execution", costs="costs", review="evidence"),
                rows_ref=_ref(rows), selected=selected, market_ref=_ref(identities[selected]),
                pair_ref=_ref(body["handoff"]), costs_ref=_ref(body["fee_packet"]),
                review_at=body["review_at"], summary_ref=_ref(body["summary"]), body_ref=_ref(body))


def validate(body, independent):
    """Raise ValueError on a mismatch. Return no approval or credit on agreement."""
    if type(independent) is not dict or _packed(example(body)) != _packed(independent):
        raise ValueError("synthetic review linkage differs")
