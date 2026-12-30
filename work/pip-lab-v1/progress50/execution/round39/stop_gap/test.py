"""PIP-363. Isolate just the raw body decoder and the ordinary synthetic /order path."""
import ast
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
HERE = Path(__file__).resolve().parent
SCREEN = HERE.parents[2] / "steps/screen"
KIT = HERE.parents[1] / "round37"
VERSIONS = dict(before="2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
                revision="f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035")
MARKET = "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"


def helper(name, expected):
    path = KIT / name
    assert sha256(path.read_bytes()).hexdigest() == expected
    return run_path(str(path))


kit = helper("check.py", "af7a0bcd881293bd40d8e565a6aa30c8dc54adcfba8040f1b3ff3713c78a0bd8")
seed = helper("seed.py", "64d599e1f2ca822f0b2b7fd54342d7c6840aed5b9ef0617f44b0cfee92a661cd")
row = seed["seed"]("decoder", "keep", "consistent", "invented")
candidate = SimpleNamespace(**row["candidate"])
blocked = kit["Unavailable"]


def isolate(version):
    folder = SCREEN / version / "data"
    app = ast.parse(kit["pinned"](folder / "market_checks.py", MARKET))
    unique, = [n for n in app.body if getattr(n, "name", "") == "_unique"]
    request, = [n for n in app.body if getattr(n, "name", "") == "_request"]
    main, = request.body
    decode = ast.parse("def decode(body):\n url = QUOTE").body[0]
    decode.body += [x for x in main.body if 90 <= x.lineno <= 94]
    assert len(decode.body) == 4 and "json.loads(body," in ast.unparse(decode)
    assert "ArithmeticError" in ast.unparse(main.handlers[-1].type)
    path = folder / "entry_quotes.py"
    env = kit["isolate"](path, VERSIONS[version])
    env.update(json=json, QUOTE="synthetic_order")
    order = ast.parse(kit["pinned"](path, VERSIONS[version]))
    leg, = [n for n in order.body if getattr(n, "name", "") == "_leg"]
    start = next(i for i, n in enumerate(leg.body) if isinstance(n, ast.Assign)
                 and isinstance(n.value, ast.Await) and "client, 'GET', QUOTE," in ast.unparse(n))
    first = start + 1
    end = next(i for i in range(first, len(leg.body)) if isinstance(leg.body[i], ast.Try))
    assert len(leg.body[first:end]) == 8 and ast.unparse(leg.body[end-1]) == "impact = _impact(data)"
    check = ast.parse("def check(data,c,src,dst,raw,labels):\n return minimum, impact").body[0]
    # No alternate attempts. Include source envelope/marker checks omitted by the older kit.
    check.body = leg.body[first:end] + leg.body[end].body + leg.body[end+1:-1] + check.body
    module = ast.Module([unique, decode, check], [])
    assert not any(isinstance(n, (ast.AsyncFunctionDef, ast.Await, ast.Import, ast.ImportFrom,
                                  ast.Global, ast.Nonlocal)) for n in ast.walk(module))
    exec(compile(module, "<pinned synchronous checks>", "exec"), env)
    return env


def packed(x):
    # The only non-integer in the seed is exactly representable 0.25.
    return json.dumps(x, default=float, separators=(",", ":"), allow_nan=False)


def probes(side):
    clean = packed(row[side])
    def append(fragment):
        return clean[:-1] + "," + fragment + "}"

    def change(marker, value):
        assert clean.count(marker) == 1
        return clean.replace(marker, value)

    yield "control", clean, "KK"
    for i, raw in enumerate(["", "{", "[]", "null", "1", "false", '"object"', "NaN",
                              clean + "{}", clean[:-1]+",}", '{"bad":1e}', '{"value":'+"9"*5000+"}"]):
        yield "malformed_or_nonobject_" + str(i), raw, "DD"
    for i, extra in enumerate(['"router":"metis"', '"ro\\u0075ter":"metis"',
                               '"provider":{"cost":1,"cost":2}', '"provider":[{"id":1,"id":2}]']):
        yield "duplicate_" + str(i), append(extra), "DD"
    yield "nested_step_duplicate", clean.replace('"bps":10000', '"bps":10000,"bps":10000', 1), "DD"
    for name in ("transaction", "swapTransaction", "swapInstruction", "taker", "receiver", "payer",
                 "error", "errorMessage", "errorCode"):
        yield "top_" + name, append('"' + name + '":"marker"'), "HH"
        yield "nested_" + name, append('"provider":{"' + name + '":"marker"}'), "KK"
    for name, value, expected in (("transaction", "null", "KK"), ("payer", '""', "KK"),
                                  ("error", "false", "KK"), ("errorMessage", "[]", "KK"),
                                  ("errorCode", "false", "HH")):
        yield "empty_" + name, append('"' + name + '":' + value), expected
    points = '"priceImpact":0.25'
    for raw in ("NaN", "Infinity", "-Infinity", "1e400"):
        yield "impact_" + raw, change(points, '"priceImpact":' + raw), "HH"
        yield "other_" + raw, append('"provider":{"aux":' + raw + '}'), "KK"
        yield "percent_" + raw, clean.replace('"percent":100', '"percent":' + raw, 1), "KH"
    yield "exponent_overflow", change(points, '"priceImpact":1e9999999999999999999'), "DD"
    yield "small_finite", change(points, '"priceImpact":1e-400'), "KK"
    yield "wrong_impact_marker", change(points, '"priceImpact":{"$decimal":"0.25"}'), "HH"
    yield "ignored_marker", append('"provider":{"$decimal":"not numeric"}'), "KK"
    yield "legacy_bad_nested", append('"priceImpactPct":{"value":[false]}'), "KH"
    yield "legacy_bad_constant", append('"priceImpactPct":NaN'), "KH"
    yield "fee_bad_constant", append('"platformFee":{"feeBps":0,"amount":Infinity}'), "KH"
    yield "repeated_consistent_digits", change(points, '"priceImpact":0.25'+'0'*63+
                                              ',"priceImpactPct":"0.0025"'), "KH"
    yield "small_mirrored", change(points, '"priceImpact":1e-1025,"priceImpactPct":"0"'), "KH"
    yield "unwrapped", '{"provider":' + clean + '}', "HH"


def check_pair(api, side, raw):
    labels = {}
    amount = row["quantity"]
    for leg in ("buy", "sale"):
        wire = raw if leg == side else packed(row[leg])
        try:
            document = api["decode"](bytearray(wire, "utf-8"))
        except (blocked, TypeError, KeyError, ValueError, RecursionError, AttributeError, ArithmeticError):
            return "D"
        try:
            q = row[leg]
            amount, impact = api["check"](document, candidate, q["inputMint"], q["outputMint"], amount, labels)
            if impact > 1:
                return "H"
        except (blocked, TypeError, KeyError, ValueError, AttributeError, OverflowError):
            return "H"
    return "K"


def run():
    apis = [isolate(v) for v in VERSIONS]
    for api in apis:
        assert api["decode"](bytearray(b'{"x":0.1234567890123456789}'))["x"] == Decimal("0.1234567890123456789")
        assert type(api["decode"](bytearray(b'{"$decimal":"0.25"}'))) is dict
        # Equivalent mirrored values around the new 64-digit representation boundary.
        def mirror(zeros):
            return api["decode"](bytearray('{"priceImpact":0.25' + "0"*zeros +
                                            ',"priceImpactPct":"0.0025"}', "utf-8"))
        short, long = mirror(62), mirror(63)
        assert short == long and api["_impact"](short) == 0.25
        assert api["_impact"]({"priceImpact": long["priceImpact"]}) == 0.25
        try:
            value = api["_impact"](long)
        except blocked:
            assert api is apis[1]
        else:
            assert api is apis[0] and value == 0.25
    counts = Counter()
    for side in ("buy", "sale"):
        for name, raw, expected in probes(side):
            result = "".join(check_pair(api, side, raw) for api in apis)
            assert result == expected, (side, name, result, expected)
            counts[result] += 1
    print(counts.total(), "paired comparisons", dict(counts))


if __name__ == "__main__":
    run()
