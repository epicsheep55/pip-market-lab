"""Cross-check separately retained cost evidence against a reconstructed quote binding."""
from decimal import Decimal
import hashlib
import json
import math
import re


_DATES = ("buy_at", "buy_received_at", "sale_at", "sale_received_at", "at")
_TEXT = ("source_ref", "source", "venue", "mint", "pool", "quote_mint",
         "token_program", "cash_unit", "lot_unit")
_RAW = ("principal", "lot", "sale_minimum")
_BINDING = frozenset(_TEXT + _DATES + _RAW)
_REVIEW = frozenset(("binding", "terms", "validated_at", "expires_at", "digest"))
_TERMS = frozenset(("principal", "entry_fees", "rent", "sale_minimum", "exit_fees"))


def _instant(value):
    if type(value) not in (int, float) or value <= 0:
        return None
    if type(value) is float and not math.isfinite(value):
        return None
    return Decimal(str(value))


def _object(value, keys):
    return type(value) is dict and value.keys() == keys and all(type(k) is str for k in value)


def _join(expected, review, review_at):
    if not _object(expected, _BINDING) or not _object(review, _REVIEW):
        return ("join_shape",)
    if (not all(type(expected[k]) is str and expected[k].strip() for k in _TEXT)
            or not re.fullmatch("[0-9a-f]{64}", expected["source_ref"])
            or expected["source"] != "https://api.jup.ag/swap/v2/order"
            or expected["venue"] != "pumpswap"
            or expected["cash_unit"] != "micro_usdc" or expected["lot_unit"] != "token_raw"
            or not all(type(expected[k]) is int and 0 < expected[k] < 2**64 for k in _RAW)
            or expected["principal"] != 500000):
        return ("join_expected",)
    recorded = review["binding"]
    # Python treats True, 1 and 1.0 as equal. Exact scalar types are part of the binding.
    if (not _object(recorded, _BINDING)
            or any(type(recorded[k]) is not type(v) or recorded[k] != v for k, v in expected.items())):
        return ("join_binding",)
    terms = review["terms"]
    if (not _object(terms, _TERMS)
            or any(type(terms[k]) is not int or terms[k] != expected[k]
                   for k in ("principal", "sale_minimum"))):
        return ("join_terms",)
    times = [_instant(expected[k]) for k in _DATES]
    times.extend(_instant(t) for t in (review["validated_at"], review_at, review["expires_at"]))
    if None in times or times != sorted(times) or times[-2] >= times[-1]:
        return ("join_time",)
    payload = {k: review[k] for k in _REVIEW if k != "digest"}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                     allow_nan=False).encode("ascii")
    if type(review["digest"]) is not str or review["digest"] != hashlib.sha256(raw).hexdigest():
        return ("join_digest",)
    return ()


def check(expected, review, review_at):
    """The caller checks the quote evidence and all individual fee components."""
    try:
        return _join(expected, review, review_at)
    except (ValueError, TypeError, OverflowError, RecursionError):
        return ("join_malformed",)
