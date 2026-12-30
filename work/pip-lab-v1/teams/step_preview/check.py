"""PIP-87 offline route-plan metadata experiment. No app module is imported."""
from __future__ import annotations

import ast
from collections import Counter, namedtuple
import hashlib
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "entry_clock/boundary3/scratch"
PIN = {
    "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/market_checks.py": "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "live/exchange.py": "a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11",
    "live/routes.py": "28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
}
PURE = {
    "data/entry_quotes.py": ["_route", "_raw"],
    "data/market_checks.py": ["_unique"],
    "live/routes.py": ["_require", "_amount", "_plan"],
}
Leg = namedtuple("Leg", "label pool src dst debit credit bps")
target = SimpleNamespace(mint="target", pair="example", quote_mint="settlement",
                         dex_id="pumpswap")


class Unavailable(Exception):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_helpers():
    # Narrow stand-ins for value containers, public labels and the metadata error.
    scope = {"__builtins__": {k: getattr(__import__("builtins"), k) for k in (
        "ValueError", "abs", "all", "any", "dict", "int", "isinstance", "iter",
        "len", "list", "next", "str", "sum", "tuple", "type", "zip")},
        "_Leg": Leg, "Unavailable": Unavailable, "USDC": "settlement", "WSOL": "bridge",
        "_DEXES": {"pumpswap": ("Pump.fun Amm",)}, "re": re}
    for file, expected in PIN.items():
        source = (SOURCE / file).read_bytes()
        if digest(source) != expected:
            raise RuntimeError("Source changed, review required for " + file)
        if file not in PURE:
            continue
        tree = ast.parse(source)
        if file == "live/routes.py":
            leg = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "_Leg")
            assert tuple(n.target.id for n in leg.body if isinstance(n, ast.AnnAssign)) == Leg._fields
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in PURE[file]]
        assert sorted(n.name for n in nodes) == sorted(PURE[file])
        assert not any(n.decorator_list for n in nodes)
        assert not any(isinstance(child, (ast.Import, ast.ImportFrom))
                       for n in nodes for child in ast.walk(n))
        exec(compile(ast.Module(nodes, []), file, "exec"), scope)
    return scope


def as_json(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False)


def fixtures(src, dst):
    # Manual expectations for the original two isolated functions, never a changed parser.
    # Each letter refers to one stage. P = returned, F = refused, D = duplicate on input.
    info = dict(label="Pump.fun Amm", ammKey="example", inputMint=src, outputMint=dst,
                inAmount="410000", outAmount="812340")
    step = dict(swapInfo=info, bps=10000, percent=100)
    base = as_json(step)
    short = dict(swapInfo=info, bps=10000)
    yield "baseline", "PP", base
    yield "optional_number", "PF", as_json(dict(step, usdValue=0.41))
    yield "optional_zero", "PF", as_json(dict(step, usdValue=0))
    yield "optional_reordered", "PF", as_json(dict(usdValue=1, **step))
    for name, val in (
            ("null", None), ("string", "0.41"), ("bool", True), ("negative", -1),
            ("array", []), ("object", {})):
        yield "usd_" + name, "PF", as_json(dict(step, usdValue=val))
    for name, token in (("overflow", "1e999"), ("nan", "NaN"), ("infinity", "Infinity")):
        yield "usd_" + name, "PF", base[:-1] + ',"usdValue":' + token + '}'
    yield "unknown_fourth", "PF", as_json(dict(step, other=0.41))
    yield "case_variant", "PF", as_json(dict(step, usdvalue=0.41))
    yield "missing_percent", "PP", as_json(short)
    yield "usd_replaces_percent", "PP", as_json(dict(short, usdValue=0.41))
    yield "bad_usd_replaces_percent", "PP", as_json(dict(short, usdValue="invalid"))
    yield "unknown_replaces_percent", "PP", as_json(dict(short, other=True))
    yield "nested_usd", "PP", as_json(dict(step, swapInfo=dict(info, usdValue=0.41)))
    yield "nested_dynamic", "PP", as_json(dict(step, swapInfo=dict(info, candidateSwaps=[{}])))
    for name, val in (("mismatch", 99), ("bool", True), ("string", "100"),
                      ("null", None), ("object", {})):
        yield "percent_" + name, "PP", as_json(dict(step, percent=val))
    yield "percent_mismatch_with_usd", "PF", as_json(dict(step, percent=99, usdValue=1))
    yield "bps_mismatch", "FP", as_json(dict(step, bps=9999))
    yield "bps_bool", "FF", as_json(dict(step, bps=True))
    yield "bps_float", "FF", as_json(dict(step, bps=10000.0))
    yield "missing_bps", "FF", as_json(dict(swapInfo=info, percent=100))
    yield "missing_swapInfo", "FF", as_json(dict(bps=10000, percent=100))
    yield "dynamic", "FF", as_json(dict(step, candidateSwaps=[{}]))
    yield "dynamic_empty", "PF", as_json(dict(step, candidateSwaps=[]))
    yield "dynamic_null", "PF", as_json(dict(step, candidateSwaps=None))
    yield "dynamic_with_usd", "FF", as_json(dict(step, candidateSwaps=[{}], usdValue=1))
    yield "dynamic_without_percent", "FP", as_json(dict(short, candidateSwaps=[{}]))
    yield "dynamic_empty_without_percent", "PP", as_json(dict(short, candidateSwaps=[]))
    yield "wrong_pool", "FP", as_json(dict(step, swapInfo=dict(info, ammKey="other")))
    yield "bad_amount", "FF", as_json(dict(step, swapInfo=dict(info, inAmount="0410000")))
    yield "mismatched_output", "FP", as_json(dict(step, swapInfo=dict(info, outAmount="812341")))
    yield "duplicate_bps", "DD", base[:-1] + ',"bps":9999}'
    yield "duplicate_percent", "DD", base[:-1] + ',"percent":99}'
    yield "duplicate_usd", "DD", base[:-1] + ',"usdValue":1,"usdValue":2}'
    yield "duplicate_nested", "DD", base.replace('"410000"', '"410000","inAmount":"1"')


def inspect_stage(scope, name, *args):
    try:
        value = scope[name](*args)
    except (ValueError, Unavailable, KeyError, TypeError) as exc:
        tb = exc.__traceback__
        while tb is not None and tb.tb_frame.f_code.co_name != name:
            tb = tb.tb_next
        assert tb is not None
        return "F", tb.tb_lineno, None
    return "P", None, value


def examine(scope, src, dst):
    rows = {}
    baseline = (Leg("Pump.fun Amm", "example", src, dst, 410000, 812340, 10000),)
    for label, expected, text in fixtures(src, dst):
        assert label not in rows
        try:
            item = json.loads(text, object_pairs_hook=scope["_unique"], parse_float=float)
        except ValueError:
            assert expected == "DD" and label.startswith("duplicate_"), label
            assert json.loads(text)  # valid JSON apart from repeated keys
            rows[label] = {"status": "DD"}
            continue
        early, rline, _ = inspect_stage(scope, "_route", target, {"routePlan": [item]},
                                        src, dst, 410000, 812340)
        late, pline, plan = inspect_stage(scope, "_plan", [item])
        assert early + late == expected, (label, early, late, rline, pline)
        if label == "baseline":
            assert plan == baseline
        if label.startswith("optional_"):
            assert pline == 253 and set(item) == {"bps", "percent", "swapInfo", "usdValue"}
            assert type(item["bps"]) is int and len(item) == 4
        rows[label] = {"status": early + late, "step_fields": len(item),
                       "route_stop": rline, "plan_stop": pline,
                       "same_leg_as_baseline": None if plan is None else plan == baseline}
    return rows


def main():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    scope = read_helpers()
    rows = examine(scope, "settlement", "target")
    assert rows == examine(scope, "target", "settlement")
    counts = dict(Counter(row["status"] for row in rows.values()))
    record = {"checker_sha256": digest(Path(__file__).read_bytes()), "reference_sha256": PIN,
              "runtime": sys.version.split()[0], "metadata_helpers": PURE,
              "directions_equal": True, "directions": 2, "cases_each": len(rows),
              "status": "Independent _route then _plan. P returned, F raised, DD duplicate before both.",
              "counts_per_direction": counts, "identical_results_per_direction": rows}
    encoded = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode("ascii")
    path = HERE / "Checks.json"
    if sys.argv[1:] == ["--record"]:
        with path.open("xb") as file:
            file.write(encoded)
    elif sys.argv[1:]:
        raise RuntimeError("Unexpected argument")
    if path.read_bytes() != encoded:
        raise RuntimeError("Receipt mismatch")
    print(len(rows) * 2, "directional cases. Each direction", counts)
    print("Checks.json SHA-256", digest(encoded))


if __name__ == "__main__":
    main()
