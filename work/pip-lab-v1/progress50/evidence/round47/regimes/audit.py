"""Strict in-memory decoder for the synthetic handoff. No file or network inputs.

Only the envelope and body key sets belong here. The inner validators must
check each field and its provenance. A mode label cannot authenticate data.
"""
from decimal import Decimal
import json
import math
import unicodedata


MAX_BYTES = 262144
MAX_DEPTH = 20
MAX_ITEMS = 1024
MAX_KEYS = 128
MAX_NODES = 16384
MAX_NAME = 64
MAX_TEXT = 1024
_TOP = {"mode", "body", "independent"}
_BODY = {"rows", "selected", "handoff", "fee_packet", "review_at", "summary"}


def _depth(text):
    # Bound nesting before the recursive JSON parser sees the document.
    # The parser itself verifies delimiter matching and JSON syntax.
    level = 0
    quoted = escaped = False
    for ch in text:
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "[{":
            level += 1
            if level > MAX_DEPTH:
                raise ValueError
        elif ch in "]}":
            level -= 1
            if level < 0:
                raise ValueError
    if quoted or level:
        raise ValueError


def _text(value, limit):
    if (len(value) > limit or not unicodedata.is_normalized("NFC", value)
            or any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in value)):
        raise ValueError


def _object(pairs):
    if len(pairs) > MAX_KEYS:
        raise ValueError
    result = {}
    for key, value in pairs:
        if not key or key in result:
            raise ValueError
        _text(key, MAX_NAME)
        result[key] = value
    return result


def _integer(token):
    if token == "-0" or len(token.lstrip("-")) > 20:
        raise ValueError
    return int(token)


def _floating(token):
    if len(token) > 64:
        raise ValueError
    number = float(token)
    if (not math.isfinite(number) or Decimal(str(number)) != Decimal(token)
            or (number == 0 and token.startswith("-"))):
        raise ValueError
    return number


def _constant(_):
    raise ValueError


def _bounds(root):
    seen = 0
    pending = [root]
    while pending:
        value = pending.pop()
        seen += 1
        if seen > MAX_NODES:
            raise ValueError
        if type(value) is list:
            if len(value) > MAX_ITEMS:
                raise ValueError
            pending.extend(value)
        elif type(value) is dict:
            pending.extend(value.values())
        elif type(value) is str:
            _text(value, MAX_TEXT)


def decode(raw: bytes) -> dict:
    """Accept a bounded UTF-8 JSON object or raise ValueError without logging inputs."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Expected bounded immutable bytes")
    try:
        text = raw.decode("utf-8", errors="strict")
        _depth(text)
        packet = json.loads(text, object_pairs_hook=_object, parse_constant=_constant,
                            parse_int=_integer, parse_float=_floating)
        if (type(packet) is not dict or packet.keys() != _TOP
                or packet["mode"] != "synthetic-only"
                or type(packet["body"]) is not dict or packet["body"].keys() != _BODY
                or type(packet["independent"]) is not dict):
            raise ValueError
        _bounds(packet)
        return packet
    except (ArithmeticError, ValueError, RecursionError):
        raise ValueError("Invalid synthetic envelope") from None
