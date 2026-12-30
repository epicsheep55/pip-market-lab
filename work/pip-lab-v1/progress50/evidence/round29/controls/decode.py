"""Bounded JSON decoding for a single offline evidence document.

One MiB of strict UTF-8. At most 64 open containers, including the root
object. Keys and strings exclude control characters, format characters and
unpaired surrogates. The caller validates individual fields.
"""
import json
import unicodedata


MAX_BYTES = 1 << 20
MAX_DEPTH = 64
MAX_INTEGER = (1 << 53) - 1


def _bound_depth(text):
    """Limit nesting before the recursive JSON parser allocates a parse tree."""
    depth = 0
    quoted = escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise ValueError("JSON nesting limit exceeded")
        elif char in "]}":
            depth -= 1


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _integer(token):
    if len(token) > 17:
        raise ValueError("Integer outside safe range")
    value = int(token)
    if not -MAX_INTEGER <= value <= MAX_INTEGER:
        raise ValueError("Integer outside safe range")
    return value


def _unsupported_number(_):
    raise ValueError("Only integer JSON numbers are supported")


def _check_strings(value):
    if type(value) is str:
        if any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in value):
            raise ValueError("Unsupported character in JSON string")
    elif type(value) is dict:
        for key, item in value.items():
            _check_strings(key)
            _check_strings(item)
    elif type(value) is list:
        for item in value:
            _check_strings(item)


def decode(raw: bytes) -> dict:
    """Decode one object. Refuse malformed input without echoing its contents."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Expected a nonempty byte document of at most 1 MiB")
    try:
        text = raw.decode("utf-8", errors="strict")
        _bound_depth(text)
        document = json.loads(text, object_pairs_hook=_object, parse_int=_integer,
                              parse_float=_unsupported_number, parse_constant=_unsupported_number)
        if type(document) is not dict:
            raise ValueError("Expected a JSON object")
        _check_strings(document)
        return document
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Invalid UTF-8 JSON document") from None
