"""Standalone offline proposal for a buffered public /order response only."""
from decimal import Decimal, localcontext
import json

LIMIT = 196_608


class InvalidQuote(ValueError):
    """A bounded diagnostic with no provider text."""


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _constant(_token):
    raise ValueError


def _decimal(text):
    value = Decimal(text)
    if not value.is_finite():
        raise ValueError
    return value


def decode(body: bytes | bytearray) -> dict:
    """Decode one object. No schema inference, retry, network or logging."""
    value = None
    if type(body) in (bytes, bytearray) and 0 < len(body) <= LIMIT:
        try:
            with localcontext():
                value = json.loads(body, object_pairs_hook=_unique, parse_float=_decimal,
                                   parse_constant=_constant)
            if type(value) is dict:
                return value
        except (ValueError, ArithmeticError, RecursionError):
            pass
    # Raise outside the handler so the JSON exception cannot retain the body.
    del body, value
    raise InvalidQuote("invalid quote") from None
