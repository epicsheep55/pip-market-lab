"""Only isolated, pinned pure trial02 functions and synthetic 50-cent pairs."""
from __future__ import annotations
import ast
from dataclasses import make_dataclass, replace
from decimal import Decimal
from hashlib import sha256
from math import inf, nan, nextafter
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "operator/trial02"
SOURCES = (
    ("agents/common.py", "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1", "number fresh"),
    ("agents/proof.py", "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b", "count quote_problem QUOTE_TTL"),
    ("data/route_preview.py", "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b", "priced"),
    ("data/entry_quotes.py", "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c", "clear_quote check_preview_rate"),
)
REASON = "USDC price changed during voting. Fresh quotes needed"


def isolated():
    scope = dict(Decimal=Decimal, replace=replace)
    for name, digest, fields in SOURCES:
        data = (ROOT / name).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError("Source changed: " + name)
        keep = {}
        for node in ast.parse(data).body:
            if isinstance(node, ast.FunctionDef):
                keep[node.name] = node
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "QUOTE_TTL":
                keep["QUOTE_TTL"] = node
        code = ast.Module([keep[field] for field in fields.split()], [])
        exec(compile(code, name, "exec"), scope)
    scope["route_preview"] = SimpleNamespace(priced=scope["priced"])
    return scope["priced"], scope["check_preview_rate"], scope["quote_problem"]


def pair():
    values = dict(mint="fixture", pair="pool", mint_decimals=6, price=.5,
                  quote_mint_in_scope="fixture", quote_pool="pool", quote_at=995, exit_quote_at=998,
                  quote_status="verified", quote_full=True, entry_quote_raw=500_000,
                  tokens_quote_raw=1_000_000, return_quote_raw=495_000, impact_pct=.25,
                  quote_usdc_price=None)
    return make_dataclass("Synthetic", list(values), frozen=True)(**values)


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    priced, check_rate, problem = isolated()
    order = pair()
    plan = SimpleNamespace(amount=.5)
    good = (.995, nextafter(.995, inf), 1, 1., nextafter(1., inf), 1.001,
            nextafter(1.005, -inf), 1.005)
    bad = (nextafter(.995, -inf), nextafter(1.005, inf), True, False, None, "1.0",
           Decimal("1"), 0, nan, inf, -inf)
    cleared = dict(quote_at=None, exit_quote_at=None, entry_quote_raw=None, tokens_quote_raw=None,
                   return_quote_raw=None, impact_pct=None, quote_pool="", quote_mint_in_scope="",
                   quote_full=False, quote_usdc_price=None, quote_status=REASON)
    def outcome(candidate, rate, valid, retained):
        assert priced(candidate, rate) is valid
        observed = check_rate(candidate, rate)
        if retained:
            assert observed is candidate and problem(observed, plan, 1000) == ""
        else:
            assert observed == replace(candidate, **cleared) and problem(observed, plan, 1000) == REASON

    total = kept = 0
    for rate, valid in [(x, True) for x in good] + [(x, False) for x in bad]:
        outcome(order, rate, valid, True)
        for stored in (.995, 1., 1.005):
            build = replace(order, quote_usdc_price=stored)
            assert problem(build, plan, 1000) == ""
            retain = valid and rate == stored
            outcome(build, rate, valid, retain)
            total += 1
            kept += int(retain)
    metadata = ((0, .5, True), (18, .5, True), (19, .5, False), (-1, .5, False),
                (True, .5, False), (None, .5, False), (6., .5, False), (6, True, False),
                (6, 1e-20, True), (6, 1e20, True), (6, 0, False), (6, nan, False),
                (6, inf, False), (6, None, False))
    for decimals, price, ok in metadata:
        candidate = replace(order, quote_usdc_price=1., mint_decimals=decimals, price=price)
        outcome(candidate, 1., ok, ok)
    malformed = replace(order, quote_usdc_price=True)
    assert check_rate(malformed, 1.) is malformed
    assert problem(malformed, plan, 1000) == "Invalid USDC price for this quote"
    assert problem(order, plan, 1056) == "Entry quote expired or missing"
    return dict(order_kept=len(good)+len(bad), build_kept=kept, build_cleared=total-kept,
                metadata=len(metadata), malformed_stored_bool_rejected_by_proof=True)


if __name__ == "__main__":
    print(verify())
