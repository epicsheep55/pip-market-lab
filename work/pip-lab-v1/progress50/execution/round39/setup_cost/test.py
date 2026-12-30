"""Compare two fixed source copies. Only pure quote checks run on invented inputs."""
import ast
from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
import re
from runpy import run_path
import sys
from types import SimpleNamespace as NS

assert sys.version_info[:2] == (3, 12) and __debug__
here = Path(__file__).resolve().parent
screen = here.parents[2] / "steps/screen"
seed = run_path(str(here.parents[1] / "round37/seed.py"))
U, W, T, P, B = (seed[k] for k in "UWTPB")
module = "data/entry_quotes.py"
pins = {
    "before": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "revision": "f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035",
}


def inventory(version):
    root = screen / version
    files = {f.relative_to(root).as_posix(): f.read_bytes()
             for folder in ("", "agents", "core", "dashboard", "data", "live")
             for f in (root / folder).glob("*.py") if not f.name.startswith("test")}
    assert sha256(files[module]).hexdigest() == pins[version]
    users = {k for k, v in files.items() if k != module and b"entry_quotes" in v}
    assert users == {"core/pipeline.py", "data/feeds.py"}
    imports = {a.name for k in users for n in ast.walk(ast.parse(files[k]))
               if isinstance(n, ast.ImportFrom) and n.module == "data.entry_quotes" for a in n.names}
    assert imports == {"enrich_quotes", "clear_quote", "check_preview_rate", "public_leads"}
    assert b"async def _leg(" in files["data/market_checks.py"]
    return files


before, revision = map(inventory, pins)
assert before.keys() == revision.keys() and len(before) == 101
assert [k for k in before if before[k] != revision[k]] == [module]


class Blocked(ValueError):
    pass


def checks(files):
    tree = ast.parse(files[module])
    nodes = {n.name: n for n in tree.body if hasattr(n, "name")}
    selected = ("_BridgeMismatch", "_raw", "_impact", "_reject_split_detour", "_route", "_screen_metadata")
    pure = [n for n in tree.body if getattr(n, "name", "") in selected or
            (isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in ("_DEXES", "_RAYDIUM"))]
    assert not any(isinstance(n, (ast.AsyncFunctionDef, ast.Import, ast.ImportFrom)) for n in pure)
    env = dict(Decimal=Decimal, localcontext=localcontext, MAX_SLIPPAGE_PCT=1, re=re,
               Unavailable=Blocked, Candidate=NS, USDC=U, WSOL=W, mint_address=lambda p: p == B)
    exec(compile(ast.Module(pure, []), "<isolated route checks>", "exec"), env)
    branch, = [n for n in nodes["_leg"].body if isinstance(n, ast.If) and ast.unparse(n.test) == "preview_point"]
    assert isinstance(branch.body[-1], ast.Return)
    assert "route_preview.measure" in ast.unparse(branch) and "_route(" in ast.unparse(branch)
    assert "_impact(" not in ast.unparse(branch) and "_screen_metadata" not in ast.unparse(branch)
    assert ast.unparse(nodes["_leg"]).index("if preview_point:") < ast.unparse(nodes["_leg"]).index("_impact(data)")
    return env, [ast.dump(n) for n in (branch, nodes["_route"], nodes["public_leads"],
                                       nodes["check_preview_rate"], nodes["clear_quote"])]


old, old_parts = checks(before)
new, new_parts = checks(revision)
assert old_parts == new_parts
assert "_screen_metadata" not in old and "_screen_metadata" in new


def accepted(env, x, preview=False):
    """Only the shared route stage is modeled for preview, no instruction decoding."""
    raw, labels, c = x["quantity"], {}, NS(**x["candidate"])
    try:
        for side, src, dst in (("buy", U, T), ("sale", T, U)):
            q = x[side]
            out = int(q["outAmount"])
            if not preview:
                env["_impact"](q)
            env["_route"](c, q, src, dst, raw, out)
            if not preview and "_screen_metadata" in env:
                env["_screen_metadata"](q, src, dst, raw, out, labels)
            raw = int(q["otherAmountThreshold"])
        return True
    except Blocked:
        return False


controls = original_holds = new_holds = preview_checks = 0
for direct in (True, False):
    for label in ("Pump.fun Amm", "Raydium", "Raydium CLMM", "Raydium CP"):
        x = seed["seed"]("control", "keep", "consistent", "synthetic", direct=direct)
        pump = label == "Pump.fun Amm"
        if not pump:
            x["candidate"]["dex_id"] = "raydium"
        for side in ("buy", "sale"):
            q = x[side]
            q["priceImpactPct"] = "0.0025"
            for hop in q["routePlan"]:
                if hop["swapInfo"]["ammKey"] == P:
                    hop["swapInfo"]["label"] = label
        assert accepted(old, x) and accepted(new, x)
        controls += 1
        if pump:
            assert accepted(old, x, True) and accepted(new, x, True)
            preview_checks += 1
        for side in ("buy", "sale"):
            for change in ("pool", "percent", "impact"):
                y = deepcopy(x)
                q = y[side]
                hop, = (h for h in q["routePlan"] if h["swapInfo"]["ammKey"] == P)
                if change == "pool":
                    hop["swapInfo"]["ammKey"] = B
                elif change == "percent":
                    hop["percent"] = 99
                else:
                    q["priceImpactPct"] = "-0.0025"
                assert accepted(old, y) == (change != "pool") and not accepted(new, y)
                original_holds += change == "pool"
                new_holds += change != "pool"
                if pump:
                    assert accepted(old, y, True) == accepted(new, y, True) == (change != "pool")
                    preview_checks += 1
assert (controls, original_holds, new_holds, preview_checks) == (8, 16, 32, 14)
print("101 production files compared. Order controls 8, preserved blocks 16, new holds 32.")
print("14 overlapping PumpSwap preview route-stage checks agree.")
