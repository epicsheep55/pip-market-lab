"""PIP-461. Evaluate only the pinned HTTP header guard and a token-case proposal."""
import ast
from copy import deepcopy
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace


# Byte-identical to the inspected public file. Never follow a later installation.
SOURCE = Path(__file__).resolve().parents[3] / "progress50/steps/screen/before/data/market_checks.py"
PIN = "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"
T = 1_700_000_000


def guards():
    data = SOURCE.read_bytes()
    assert sha256(data).hexdigest() == PIN, "Recheck market_checks.py"
    tree = ast.parse(data)
    request, = (fn for fn in tree.body if getattr(fn, "name", "") == "_request")
    test, = (n for n in ast.walk(request) if isinstance(n, ast.If) and n.lineno == 78)
    assert test.body[0].exc.args[0].value == "stale or invalid response"
    limit, = (n.value.value for n in tree.body if isinstance(n, ast.Assign) and n.lineno == 32)
    assert limit == 196608
    stream, = (n for n in ast.walk(request) if isinstance(n, ast.AsyncFor))
    assert stream.lineno == 84 and not any(
        isinstance(n, ast.Attribute) and n.attr == "headers" and n.lineno >= stream.lineno
        for n in ast.walk(request))
    handler, = (n for n in ast.walk(request) if isinstance(n, ast.ExceptHandler) and n.lineno == 97)
    caught = {n.id for n in handler.type.elts if isinstance(n, ast.Name)}
    assert {"KeyError", "TypeError", "ValueError", "ArithmeticError", "AttributeError", "OSError"} <= caught
    assert handler.body[0].exc.args[0].value == "unavailable"

    # Compare content-coding tokens without case sensitivity. Keep the exact TTL and size guards.
    proposal = deepcopy(test.test)
    token, = (n for n in ast.walk(proposal) if isinstance(n, ast.Compare) and n.lineno == 80)
    assert ast.unparse(token) == "r.headers.get('content-encoding', 'identity') == 'identity'"
    token.left = ast.Call(ast.Attribute(token.left, "lower", ast.Load()), [], [])
    return tuple(compile(ast.fix_missing_locations(ast.Expression(expr)), "<header guard>", "eval")
                 for expr in (test.test, proposal))


def verdict(code, *, age="0", date_age=0, encoding=None, size="128", ttl=8, delay=0):
    headers = {}
    for key, value in (("content-length", size), ("age", age), ("content-encoding", encoding)):
        if value is not None:
            headers[key] = value
    if date_age is not None:
        headers["date"] = (date_age if type(date_age) is str else
                           format_datetime(datetime.fromtimestamp(T - date_age, timezone.utc), usegmt=True))
    context = dict(__builtins__={}, int=int, r=SimpleNamespace(headers=headers), ttl=ttl,
                   time=SimpleNamespace(time=lambda: T + delay), _LIMIT=196608,
                   parsedate_to_datetime=parsedate_to_datetime)
    try:
        reject = eval(code, context)
    except (KeyError, ValueError, TypeError, OSError, ArithmeticError, AttributeError):
        return "unavailable"
    return "stale or invalid response" if reject else "pass"


def check():
    baseline, proposal = guards()
    passed, stale, malformed = "pass", "stale or invalid response", "unavailable"
    controls = [
        (dict(), passed), (dict(encoding="identity"), passed),
        (dict(age=None), passed), (dict(age="8", date_age=8), passed),
        (dict(date_age=8, delay=.001), stale), (dict(date_age=9), stale),
        (dict(date_age=-5), passed), (dict(date_age=-6), stale),
        (dict(age="0", date_age=None), malformed), (dict(age="1", date_age="bad"), malformed),
        (dict(age="9"), stale), (dict(age="-1"), stale), (dict(age="1.0"), malformed),
        (dict(age="2, 2"), malformed), (dict(age="+1"), passed), (dict(age="0_8"), passed),
        (dict(ttl="8"), malformed), (dict(ttl=None), malformed),
        (dict(ttl=-1), stale), (dict(ttl=float("nan")), stale),
        (dict(encoding="gzip"), stale), (dict(encoding="br"), stale),
        (dict(encoding="identity, gzip"), stale), (dict(encoding=""), stale),
        (dict(size="196608"), passed), (dict(size="196609"), stale),
    ]
    for inputs, expected in controls:
        assert verdict(baseline, **inputs) == verdict(proposal, **inputs) == expected, inputs
    fixes = 0
    for spelling in ("Identity", "IDENTITY", "iDeNtItY"):
        for ttl_case in ({}, dict(age="8", date_age=8)):
            assert verdict(baseline, encoding=spelling, **ttl_case) == stale
            assert verdict(proposal, encoding=spelling, **ttl_case) == passed
            fixes += 1
        for rejection in (dict(age="9"), dict(date_age=9), dict(date_age=-6),
                          dict(date_age=None), dict(size="196609"), dict(ttl=None)):
            assert verdict(baseline, encoding=spelling, **rejection) != passed
            assert verdict(proposal, encoding=spelling, **rejection) != passed
    # Header gate precedes streaming. A later re-evaluation would fail, but none occurs here.
    assert verdict(baseline, date_age=7) == passed
    assert verdict(baseline, date_age=7, delay=2) == stale
    return dict(pin=PIN, unchanged=len(controls), token_fixes=fixes, retained_blocks=18,
                age_grammar_accepted=["+1", "0_8"], date_missing="unavailable",
                ttl_seconds=8, rechecked_after_body=False, synthetic_only=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
