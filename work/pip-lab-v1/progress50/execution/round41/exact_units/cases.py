"""Synthetic JSON literal boundaries for the default Python 3.12 order decoder."""
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import sys


def literals():
    # Public JSON integers remain Python integers even beyond the token-quantity domain.
    for token in ("0", "-0", "1", "-1", "9" * 4299, "9" * 4300, "-" + "9" * 4300):
        yield token, "int"
    for power in (53, 63, 64):
        for offset in (-1, 0, 1):
            yield str(2**power + offset), "int"
            yield str(-2**power + offset), "int"
    for token in ("-0.000", "1e0", "-1.2300E+03", "0.99999999999999999999999",
                  "1.00000000000000000000001", "1e309", "-1e-400", "1e1000000",
                  "1e-10000000", "1e999999999999999999", "1e-1999999999999999997",
                  "9" * 4301 + ".0", "0." + "0" * 4300 + "1"):
        yield token, "decimal"
    for token in ("9" * 4301, "-" + "1" * 4301):
        yield token, "integer_limit"
    for token in ("1e1000000000000000000", "1e-1999999999999999998",
                  "1.1e-1999999999999999997", "10e999999999999999999",
                  "0e1000000000000000000", "-1e" + "9"*80):
        yield token, "exponent_limit"
    for token in ("+1", "01", "-01", ".5", "1.", "1.e3", "1e", "-0e+", "1E-",
                  "1e+-1", "1E++1", "1E2E3", "0x10", "1_0", "1 2", "1..2", "--2",
                  "−1", "１２", "1\u00a02"):
        yield token, "malformed"


def cases():
    """Keep parsing fidelity distinct from any later domain checks."""
    for i, (token, kind) in enumerate(literals()):
        ok = kind in ("int", "decimal")
        body = ('{"priceImpact":' + token + '}').encode("utf-8")
        yield f"numeric_{kind}_{i:02d}", body, ok, ok


def expected_tuple(token):
    """Construct the coefficient as a sequence of digits without a float conversion."""
    negative = token.startswith("-")
    digits, _, power = token.lstrip("-").lower().partition("e")
    units, _, fraction = digits.partition(".")
    coefficient = (units + fraction).lstrip("0") or "0"
    return int(negative), tuple(int(d) for d in coefficient), int(power or "0") - len(fraction)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.get_int_max_str_digits() == 4300
    counts = Counter()
    names = set()
    for (name, body, old, new), (token, kind) in zip(cases(), literals(), strict=True):
        assert name not in names and len(body) <= 196608 and old is new
        names.add(name)
        try:
            result = json.loads(body, parse_float=Decimal)["priceImpact"]
        except (ValueError, InvalidOperation) as err:
            assert not old, name
            assert type(err) is {"malformed": json.JSONDecodeError,
                                 "integer_limit": ValueError, "exponent_limit": InvalidOperation}[kind], name
        else:
            assert old, name
            if kind == "int":
                magnitude = 0
                for character in token.lstrip("-"):
                    magnitude = 10 * magnitude + int(character)
                assert type(result) is int and result == (-magnitude if token[0] == "-" else magnitude), name
            else:
                assert type(result) is Decimal and result.is_finite(), name
                assert result.as_tuple() == expected_tuple(token), name
        counts[kind] += 1
    print(len(names), "numeric literal checks", dict(counts))
