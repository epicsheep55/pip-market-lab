"""PIP-369. Isolate the approved public order body decoder without loading the application."""
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[3] / "steps/screen/refined/data/market_checks.py"
PIN = "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"


def _extract(source):
    if sha256(source).hexdigest() != PIN:
        raise RuntimeError("Unexpected public decoder source")
    tree = ast.parse(source)
    unique, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_unique"]
    request, = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_request"]
    limit, = [n for n in tree.body if isinstance(n, ast.Assign) and n.lineno == 32]
    batch, = request.body
    # For a complete bytes input the final length check is equivalent to checking every prefix.
    size, = [n for n in ast.walk(batch) if isinstance(n, ast.If) and n.lineno == 86]
    decode = ast.parse("def parse_order(body):\n url = QUOTE").body[0]
    decode.body += [size] + [n for n in batch.body if 90 <= n.lineno <= 94]
    if (len(decode.body) != 5 or ast.unparse(size.test) != "len(body) > _LIMIT"
            or ast.unparse(limit.targets[0]) != "_LIMIT" or ast.literal_eval(limit.value) != 196608):
        raise RuntimeError("Unexpected public decoder structure")
    extracted = ast.Module([limit, unique, decode], [])
    allowed = {"len", "dict", "isinstance", "ValueError", "Unavailable", "json.loads"}
    for node in ast.walk(extracted):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Await, ast.AsyncFunctionDef,
                             ast.Global, ast.Nonlocal, ast.ClassDef)):
            raise RuntimeError("Unexpected decoder dependency")
        if isinstance(node, ast.Call) and ast.unparse(node.func) not in allowed:
            raise RuntimeError("Unexpected decoder call")
    primitives = (len, dict, isinstance, ValueError, float)
    env = dict(__builtins__={v.__name__: v for v in primitives}, json=json, Decimal=Decimal,
               QUOTE=object(), Unavailable=ValueError)
    exec(compile(extracted, "<isolated public JSON decoder>", "exec", dont_inherit=True), env)
    return env["parse_order"], env["_LIMIT"]


_parse, LIMIT = _extract(SOURCE.read_bytes())


def decode(body: bytes) -> dict:
    """Return a decoded order object or raise ValueError. No transport or quote validation."""
    if type(body) is not bytes:
        raise ValueError("expected bytes")
    try:
        return _parse(body)
    except (TypeError, KeyError, ValueError, OSError, RecursionError, AttributeError,
            ArithmeticError, TimeoutError):
        raise ValueError("unavailable") from None
