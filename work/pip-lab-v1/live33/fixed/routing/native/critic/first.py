"""Why a lot and a public route cannot stand in for the original complete response."""
from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace as Record

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
TRIAL = FIXED / "operator/trial01"


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def check():
    env = dict(POOL="pool", USDC="unit", WSOL="bridge", Unavailable=ValueError)
    for filename, names in ((FIXED / "execution/fixture.py", {"body"}),
                            (TRIAL / "data/market_checks.py", {"_unique"}),
                            (TRIAL / "data/entry_quotes.py", {"_raw", "_route", "_RAYDIUM", "_DEXES"})):
        nodes = [n for n in ast.parse(filename.read_bytes()).body if
                 isinstance(n, ast.FunctionDef) and n.name in names
                 or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in names]
        require(len(nodes) == len(names) and not any(isinstance(child, (ast.Import, ast.ImportFrom))
                for n in nodes for child in ast.walk(n)), "unexpected public projection")
        exec(compile(ast.Module(nodes, []), str(filename), "exec"), env)
    candidate = Record(mint="asset", pair="pool", quote_mint="unit", dex_id="pumpswap")
    distinct = []
    for nominal in (399999, 400000):
        public = env["body"]("unit", "asset", 400000)
        public["outAmount"] = public["routePlan"][0]["swapInfo"]["outAmount"] = str(nominal)
        env["_route"](candidate, public, "unit", "asset", 400000, nominal)
        lot = (nominal * 397 + 399) // 400
        require(int(public["otherAmountThreshold"]) == lot == 397000, "wrong independent minimum")
        reverse = env["body"]("asset", "unit", lot)
        env["_route"](candidate, reverse, "asset", "unit", lot, lot)
        require(int(reverse["otherAmountThreshold"]) == (lot * 397 + 399) // 400 == 394023,
                "reverse minimum rounded down")
        distinct.append((public, reverse))
    require(distinct[0][0] != distinct[1][0] and distinct[0][1] == distinct[1][1],
            "minimum no longer collides")
    # An already collapsed dict cannot establish that the source JSON had
    # unique keys. Demonstrate the loss at the outer and inner amount.
    canonical = distinct[1][0]
    serialized = json.dumps(canonical, separators=(",", ":"))
    target = '"inAmount":"400000"'
    require(serialized.count(target) == 2, "unexpected direct route schema")
    for at in (serialized.index(target), serialized.rindex(target)):
        duplicate = serialized[:at] + '"\\u0069nAmount":"399999",' + serialized[at:]
        require(json.loads(duplicate) == canonical, "lossy decoder control")
        try:
            json.loads(duplicate, object_pairs_hook=env["_unique"])
        except ValueError:
            continue
        raise AssertionError("duplicate survived strict decoder")
    return dict(nominal_outputs=[399999, 400000], same_minimum=397000,
                same_reverse_minimum=394023, duplicate_keys_lost_by_plain_json=2,
                duplicate_keys_refused_by_stage=2, public_fields_only=True, network_requests=0)


if __name__ == "__main__":
    print(check())
