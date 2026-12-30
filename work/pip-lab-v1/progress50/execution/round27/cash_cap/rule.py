"""Canonicalize one JSON object already held in immutable bytes."""
import hashlib
import json
import math
import unicodedata
from decimal import Decimal


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _integer(token):
    if token == "-0":
        raise ValueError("signed_zero")
    return int(token)


def _floating(token):
    value = float(token)
    if not math.isfinite(value) or Decimal(str(value)) != Decimal(token):
        raise ValueError("unsafe_number")
    if value == 0 and token.startswith("-"):
        raise ValueError("signed_zero")
    return value


def _strings(value):
    if type(value) is str:
        value.encode("utf-8", errors="strict")  # Reject escaped lone surrogates.
        if not unicodedata.is_normalized("NFC", value):
            raise ValueError("non_nfc")
    elif type(value) is dict:
        for key, item in value.items():
            _strings(key)
            _strings(item)
    elif type(value) is list:
        for item in value:
            _strings(item)


def freeze(raw: bytes) -> tuple[bytes, str]:
    """Return canonical bytes and their SHA-256 hex digest, or raise ValueError."""
    if type(raw) is not bytes:
        raise ValueError("immutable_bytes_required")
    try:
        record = json.loads(raw.decode("utf-8", errors="strict"),
                            object_pairs_hook=_unique, parse_int=_integer,
                            parse_float=_floating, parse_constant=_floating)
        if type(record) is not dict:
            raise ValueError("object_required")
        _strings(record)
        canonical = json.dumps(record, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, allow_nan=False).encode("ascii")
    except (ArithmeticError, ValueError, RecursionError):
        raise ValueError("invalid_snapshot") from None
    return canonical, hashlib.sha256(canonical).hexdigest()
