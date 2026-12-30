"""PIP-369. Validate the isolated source boundary and tiny invented wire inputs."""
import ast
from decimal import Decimal
import math
from pathlib import Path
from runpy import run_path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
base = run_path(str(Path(__file__).with_name("baseline.py")))
decode, limit = base["decode"], base["LIMIT"]
raw = base["SOURCE"].read_bytes()
assert limit == 196608
try:
    base["_extract"](raw + b"\n")
except RuntimeError:
    pass
else:
    raise AssertionError("changed source accepted")

tree = ast.parse(raw)
request, = [n for n in tree.body if getattr(n, "name", "") == "_request"]
load, = [n for n in ast.walk(request) if isinstance(n, ast.Call) and ast.unparse(n.func) == "json.loads"]
assert [ast.unparse(v) for v in load.args] == ["body"]
assert {k.arg: ast.unparse(k.value) for k in load.keywords} == {
    "object_pairs_hook": "_unique", "parse_float": "Decimal if url == QUOTE else float"}
assert "if not isinstance(data, dict)" in ast.unparse(request)
assert "body.extend(chunk)" in ast.unparse(request)
assert set(base["_parse"].__globals__) == {"__builtins__", "json", "Decimal", "QUOTE", "Unavailable",
                                          "_LIMIT", "_unique", "parse_order"}

full = b"{}" + b" " * (limit - 2)
accept = [
    (b"{}", {}), (full, {}),
    (b'{"i":27,"d":1.0,"small":1e-400,"wide":1e400}',
     {"i": 27, "d": Decimal("1.0"), "small": Decimal("1e-400"), "wide": Decimal("1e400")}),
    (b'{"d":1.000000000000000000000001}', {"d": Decimal("1.000000000000000000000001")}),
    (b'{"a":[{"n":2},{"n":false},null,"9"]}', {"a": [{"n": 2}, {"n": False}, None, "9"]}),
    (b'{"$decimal":"0.1"}', {"$decimal": "0.1"}),
    ('{"a":"plain"}'.encode("utf-8-sig"), {"a": "plain"}),
    ('{"a":"plain"}'.encode("utf-16"), {"a": "plain"}),
    ('{"a":"plain"}'.encode("utf-32"), {"a": "plain"}),
]
for body, expected in accept:
    result = decode(body)
    assert type(result) is dict and result == expected
    assert all(type(result[key]) is type(value) for key, value in expected.items())

# Python constants remain accepted within an object under the pinned baseline.
for token, sign in ((b"NaN", 0), (b"Infinity", 1), (b"-Infinity", -1)):
    value = decode(b'{"outer":[{"n":' + token + b'}]}')["outer"][0]["n"]
    assert type(value) is float
    assert math.isnan(value) if not sign else value == sign * math.inf

reject = [
    b"", b"{", b"[]", b"false", b"0", b"null", b"NaN", b'"text"', b"{}{}", b'{"bad":1,}',
    b'{"a":1,"a":1}', b'{"a":1,"\\u0061":2}', b'{"x":[{"a":1,"a":2}]}',
    b'{"a":"\xff"}', b'{"v":1e9999999999999999999}', b'{"bad":01}', full+b" ",
]
for body in reject:
    try:
        decode(body)
    except ValueError:
        pass
    else:
        raise AssertionError("malformed, oversized or non-object input accepted")
print("Pinned source and isolation guards passed.", len(accept)+3, "accepted,", len(reject), "rejected.")

# The source specifies no nesting limit. Keep this platform-dependent observation separate.
try:
    nested = decode(b'{"x":' + b"[" * 2000 + b"0" + b"]" * 2000 + b"}")["x"]
except ValueError:
    print("Depth probe rejected by this interpreter.")
else:
    for _ in range(2000):
        assert type(nested) is list and len(nested) == 1
        nested = nested[0]
    assert type(nested) is int and nested == 0
    print("Depth probe accepted 2,000 arrays on this interpreter.")
