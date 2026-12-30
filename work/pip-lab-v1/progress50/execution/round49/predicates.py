"""Compile only pure, hash-pinned field tests. No reader, transport or coroutine is imported."""
import ast
from decimal import Decimal, localcontext
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

SCREEN = Path(__file__).resolve().parents[2] / "steps/screen"
PINS = {
    "before": ("2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
               "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"),
    "strict": ("b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
               "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b"),
}
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOL = "So11111111111111111111111111111111111111112"


class Hold(Exception):
    pass


def address(text):
    digits = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    if type(text) is not str or not 32 <= len(text) <= 44 or any(t not in digits for t in text):
        return False
    n = 0
    for t in text:
        n = 58*n + digits.index(t)
    return len(text)-len(text.lstrip("1")) + (n.bit_length()+7)//8 == 32


def source(version, filename, pin):
    path = SCREEN/version/filename
    raw = path.read_bytes()
    if path.resolve() != path or sha256(raw).hexdigest() != pin:
        raise RuntimeError("staged code changed")
    return ast.parse(raw)


@lru_cache(None)
def tests(version):
    strict = version == "strict"
    ep, mp = PINS[version]
    entry = source(version, "data/entry_quotes.py", ep)
    market = source(version, "data/market_checks.py", mp)
    proof = source(version, "agents/proof.py", "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b")
    selected = []
    for tree, names in ((market, {"_unique", "_order_decimal", "_order_constant", "_LIMIT"}),
                        (proof, {"impact_text"}),
                        (entry, {"_BridgeMismatch", "_raw", "_impact", "_route", "_RAYDIUM", "_DEXES",
                                 "_reject_split_detour", "_screen_metadata"})):
        for node in tree.body:
            name = node.targets[0].id if isinstance(node, ast.Assign) else getattr(node, "name", "")
            if name in names:
                selected.append(node)
    leg, = [n for n in entry.body if getattr(n, "name", "") == "_leg"]
    start, end = (376,393) if strict else (305,322)
    prefix = [n for n in leg.body if start <= n.lineno <= end]
    if len(prefix) != 8:
        raise RuntimeError("field checks changed")
    if any(isinstance(n, (ast.Await, ast.AsyncFunctionDef, ast.Import, ast.ImportFrom))
           for node in selected + prefix for n in ast.walk(node)):
        raise RuntimeError("not pure source")
    env = dict(Decimal=Decimal, localcontext=localcontext, re=re, USDC=USDC, WSOL=SOL,
               MAX_SLIPPAGE_PCT=1.0, mint_address=address, Candidate=SimpleNamespace, Unavailable=Hold)
    exec(compile(ast.Module(selected, []), "<pinned local predicates>", "exec"), env)
    env["_impact_text"] = env["impact_text"]
    fields = compile(ast.Module(prefix, []), "<pinned local fields>", "exec")
    if env["_LIMIT"] != 196608:
        raise RuntimeError("body bound changed")

    def leg_check(c, event, labels, *, discarded=False):
        body = event["body"]
        if type(body) is not bytes or not 0 < len(body) <= env["_LIMIT"]:
            raise Hold("body")
        with localcontext():
            if strict:
                data = json.loads(body, object_pairs_hook=env["_unique"], parse_float=env["_order_decimal"],
                                  parse_constant=env["_order_constant"])
            else:
                data = json.loads(body, object_pairs_hook=env["_unique"], parse_float=Decimal)
        if type(data) is not dict:
            raise Hold("body")
        src, dst, raw = event["src"], event["dst"], event["raw"]
        state = dict(env, data=data, src=src, dst=dst, raw=raw)
        exec(fields, state)
        out = state["out"]
        if state["impact"] > 1:
            raise Hold("impact")
        try:
            env["_route"](c, data, src, dst, raw, out)
        except env["_BridgeMismatch"]:
            if not discarded:
                raise
            # The original failed route is never used for pair metadata.
            if strict:
                env["_screen_metadata"](data, src, dst, raw, out, {})
            return None
        if discarded:
            raise Hold("missing rejected bridge")
        if strict:
            env["_screen_metadata"](data, src, dst, raw, out, labels)
        return state["minimum"]

    return leg_check
