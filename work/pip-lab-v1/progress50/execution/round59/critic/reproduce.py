"""PIP-422. Select pinned, import-free voter definitions and use invented inputs."""
import __future__
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
AGENTS = HERE.parents[2] / "steps/screen/strict/agents"
PINS = {
    "common": ("5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
               {"number", "fresh", "vote", "missing"}),
    "proof": ("74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
              {"migration_problem", "count", "quote_problem", "route_risk", "quoted_costs", "impact_text"}),
    "risk": ("71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee", {"macro_chief"}),
    "market": ("96f07dc35d0ac97749c7a732a4010063c40a6f955b38be7c7cbc7ff9d33c87a3", {"migration"}),
}


def load():
    ns = dict(Decimal=Decimal, localcontext=localcontext, MAX_SLIPPAGE_PCT=1.0)
    for module, (digest, names) in PINS.items():
        raw = (AGENTS / (module + ".py")).read_bytes()
        assert sha256(raw).hexdigest() == digest
        source = ast.parse(raw)
        if module == "proof":
            for n in source.body:
                if isinstance(n,ast.Assign) and ast.unparse(n.targets[0]) in ("QUOTE_TTL","MIGRATION_TTL"):
                    ns[ast.unparse(n.targets[0])] = ast.literal_eval(n.value)
        defs = [n for n in source.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
        assert {n.name for n in defs} == names
        assert not any(isinstance(n,(ast.Import,ast.ImportFrom,ast.Await)) for f in defs for n in ast.walk(f))
        exec(compile(ast.Module(body=defs, type_ignores=[]), module, "exec",
                     flags=__future__.annotations.compiler_flag), ns)
    assert ns["QUOTE_TTL"] == 60 and ns["MIGRATION_TTL"] == 90

    def vote(ctx, role="MACRO_CHIEF"):
        assert role in ("MACRO_CHIEF","MIGRATION")
        job = ns[role.lower()](ctx)
        try:
            job.send(None)
        except StopIteration as done:
            return done.value
        finally:
            job.close()
        raise AssertionError("Unexpected asynchronous work")
    return vote


def fixture():
    token = Box(macro_at=1000, btc_change_pct=0, sol_change_pct=0, volatility_pct=5,
                mint="asset", pair="pool", migration_mint="asset", migration_pool="pool",
                migration_source="example", migration_verified=True, migration_at=1000,
                migration_status="", dex_id="pumpswap", quote_pool="pool", quote_mint_in_scope="asset",
                quote_full=True, quote_status="verified", quote_at=990, exit_quote_at=995,
                entry_quote_raw=500000, tokens_quote_raw=993, return_quote_raw=535000,
                impact_pct=.25, quote_usdc_price=None, observed_at=1000, liquidity_usd=50000)
    return Box(now=1000, token=token, plan=Box(amount=.5, gas_usd=.02),
               limits=Box(min_entry=Decimal(".50"), max_entry=Decimal("1"), floor=Decimal("8.50")),
               halted=False, stale=False, positions=0, cash=10, equity=10, reference_only=True)


if __name__ == "__main__":
    assert __debug__
    audit = runpy.run_path(str(HERE / "audit.py"))
    vote = load()
    report = audit["check"](fixture,vote)
    # Separate adjacent-quantity control for the precision counterexample.
    matrix = []
    for precision in (28,5):
        for quantity in (500000,500001):
            ctx = fixture()
            ctx.plan.amount = .500001
            ctx.token.entry_quote_raw = quantity
            with localcontext(prec=precision):
                verdict = vote(ctx)["vote"]
                veto = audit["supplemental_hold"](ctx)
            assert bool(veto) == (quantity != 500001)
            assert (verdict == "YES") == ((precision == 28) == (quantity == 500001))
            matrix.append([precision,quantity,verdict,veto])
    report["adjacent_quantity_control"] = matrix
    print(json.dumps(report,sort_keys=True,allow_nan=False))
