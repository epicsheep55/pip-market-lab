"""Isolate two reviewed functions from static source. Python 3.12 -B -I -S."""
import ast
from decimal import Context, Decimal, localcontext
from hashlib import sha256
from pathlib import Path
import re
import sys

if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated
        or not sys.flags.no_site or not sys.dont_write_bytecode):
    raise ValueError("requires Python 3.12 -B -I -S")

_ROOT = Path(__file__).resolve().parents[6] / "outputs" / "crypto_consensus"
_PINS = {
    "impact_text": ("agents/proof.py",
                    "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
                    "633277d9aae47a6ac8f96b9dd0cd2fe2d01e67b0e4747b16333f9fa8e56c7a54"),
    "_impact": ("data/entry_quotes.py",
                "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
                "ddc4c9d829b5d3592db2cfbf7bf08cda38a7d6bc728ff78abb6f0e2717c80820"),
}
_NODES = frozenset((
    "And Assign Attribute BinOp BitOr BoolOp Call Compare Constant Expr FormattedValue "
    "FunctionDef Gt If IfExp Is IsNot JoinedStr Load Lt LtE Mult Name Not NotIn Or "
    "Raise Return Store Tuple USub UnaryOp With arg arguments keyword withitem"
).split())
_NAMES = frozenset((
    "Decimal MAX_SLIPPAGE_PCT Unavailable _impact_text abs data dict exact float "
    "impact int len localcontext ratio re round shown str type value"
).split())
_CALLS = frozenset((
    "Decimal Decimal(ratio).copy_abs Unavailable _impact_text abs data.get float "
    "len localcontext re.fullmatch round str type value.copy_abs value.is_finite"
).split())


class Unavailable(Exception):
    """Local substitute for the application exception."""


def _review(node, name):
    if (type(node) is not ast.FunctionDef or node.name != name or node.decorator_list
            or node.args.defaults or node.args.kw_defaults or node.type_params):
        raise ValueError("unexpected function")
    for part in ast.walk(node):
        if type(part).__name__ not in _NODES:
            raise ValueError("unexpected syntax")
        if isinstance(part, ast.FunctionDef) and part is not node:
            raise ValueError("nested definition")
        if isinstance(part, ast.Name) and part.id not in _NAMES:
            raise ValueError("unexpected name")
        if isinstance(part, ast.Attribute) and part.attr not in ("copy_abs", "fullmatch", "get", "is_finite"):
            raise ValueError("unexpected attribute")
        if isinstance(part, ast.Call) and ast.unparse(part.func) not in _CALLS:
            raise ValueError("unexpected call")
    if sha256(ast.dump(node).encode()).hexdigest() != _PINS[name][2]:
        raise ValueError("unreviewed function")


def _source(relative, digest):
    path = _ROOT / relative
    if path.resolve(strict=True) != path:
        raise ValueError("redirected source")
    source = path.read_bytes()
    if sha256(source).hexdigest() != digest:
        raise ValueError("unreviewed source")
    return ast.parse(source.decode("utf-8"))


def _cap():
    tree = _source("core/models.py",
                   "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a")
    node, = [n.value for n in tree.body if type(n) is ast.Assign and len(n.targets) == 1
             and type(n.targets[0]) is ast.Name and n.targets[0].id == "MAX_SLIPPAGE_PCT"]
    if type(node) is not ast.Constant or type(node.value) is not float or node.value != 1.0:
        raise ValueError("unexpected cap")
    return node.value


MAX_SLIPPAGE_PCT = _cap()


def _extract(name):
    relative, digest, _ = _PINS[name]
    tree = _source(relative, digest)
    node, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    _review(node, name)
    return node


def _build():
    scope = {"__builtins__": {}, "Decimal": Decimal, "localcontext": localcontext,
             "MAX_SLIPPAGE_PCT": MAX_SLIPPAGE_PCT, "Unavailable": Unavailable,
             "abs": abs, "dict": dict, "float": float, "int": int, "len": len,
             "re": re, "round": round, "str": str, "type": type}
    # Compile individual pinned definitions only. Never run a module body.
    for name in ("impact_text", "_impact"):
        fragment = ast.Module(body=[_extract(name)], type_ignores=[])
        exec(compile(fragment, "<reviewed numeric helper>", "exec", dont_inherit=True), scope)
        if name == "impact_text":
            scope["_impact_text"] = scope.pop(name)
    return scope["_impact"]


_actual = _build()


def impact(data) -> float:
    """Run the reviewed parser only. Success does not establish route approval."""
    if type(data) is not dict or any(type(key) is not str for key in data):
        raise ValueError("plain object required")
    selected = "priceImpact" if "priceImpact" in data else "priceImpactPct"
    if not any(type(data.get(selected)) is kind for kind in
               (int, float, Decimal, str, bool, type(None), list, tuple, dict, bytes)):
        raise ValueError("unsupported input type")
    with localcontext(Context(prec=28)):
        return _actual(data)
