"""Test trial02 timing decisions conditional on a validated complete monitor."""
from __future__ import annotations
import ast
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import Path
from types import SimpleNamespace as NS


ROOT = Path(__file__).resolve().parents[3] / "operator/trial02"
PINS = {
    "core/health": "d63f2c29c108fd6d3cfb2343d9e1223128ece78a7f0092afc4f9beb99b9b6c10",
    "agents/common": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/proof": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
}


def check():
    calls = []

    def supplied(status):
        # Synthetic stand-in for an already validated monitor, no status source.
        calls.append(1)
        return status["quote_monitor"]

    env = dict(validated_monitor=supplied, Decimal=Decimal)
    for module, names in (("core/health", {"_fresh", "_quote_state"}),
                          ("agents/common", {"number", "fresh"}),
                          ("agents/proof", {"count", "quote_problem"})):
        source = (ROOT / (module + ".py")).read_bytes()
        assert sha256(source).hexdigest() == PINS[module]
        tree = ast.parse(source)
        if module == "agents/proof":
            ttl, = [n.value.value for n in tree.body if isinstance(n, ast.Assign)
                    and n.targets[0].id == "QUOTE_TTL"]
            assert ttl == 60
            env["QUOTE_TTL"] = ttl
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        assert len(nodes) == len(names)
        exec(compile(ast.Module(nodes, []), module, "exec"), env)

    start = 1798600000.125
    tick = math.ulp(start)
    deadline = start + 60
    status = dict(at=start + 5, quote_monitor=dict(complete=1, fresh_until=deadline))

    def classify(t, snapshot=status):
        recent = env["_fresh"](snapshot["at"], t, 135)
        return recent, env["_quote_state"](snapshot, t, True, recent, True, False)

    for future in (tick, 1, 2):
        assert classify(status["at"] - future) == (True, "invalid")
        assert not env["fresh"](status["at"], status["at"] - future, 60)
    assert classify(status["at"] - 2 - tick) == (False, "stale")
    assert not calls
    assert classify(status["at"]) == (True, "recent")
    pair = NS(quote_full=True, quote_status="verified", mint="A", pair="P",
              quote_pool="P", quote_mint_in_scope="A", quote_at=start, exit_quote_at=start+2.1,
              entry_quote_raw=500000, tokens_quote_raw=1, return_quote_raw=1,
              quote_usdc_price=None, impact_pct=0)
    for offset in (-tick, 0, tick, 1, 2):
        t = deadline + offset
        assert classify(t) == (True, "recent" if offset <= 0 else "expired")
        reason = env["quote_problem"](pair, NS(amount=.50), t)
        assert reason == ("" if offset <= 0 else "Entry quote expired or missing")
    assert len(calls) == 6
    replacement = dict(at=status["at"], phase="scanning", scans=[], sources={})
    assert classify(deadline, replacement) == (True, "pending")
    assert classify(deadline, dict(status, quote_monitor={})) == (True, "invalid")
    return dict(future_status_invalid=3, beyond_tolerance="stale", at_expiry="recent",
                one_float_step_after="expired", expiry_offsets=5, extension_seconds=0,
                replacement="pending", invalid_monitor="invalid", synthetic_only=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
