"""The real trial02 paper entry guard on the original unmodified synthetic ballots."""
import ast
import asyncio
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[3] / "operator" / "trial02"
SEED = HERE.parents[1] / "residual" / "unsupported.py"
PIN = "e145deed5a4182ae91f51171463d793fcfab310e137001d3fd4709ebf1a295f9"


def first_guard():
    module = ast.parse((STAGE / "core/portfolio.py").read_bytes())
    cls, = [n for n in module.body if isinstance(n, ast.ClassDef) and n.name == "Portfolio"]
    fn, = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "enter"]
    assert ast.unparse(fn.body[0]) == "b = self._book"
    first = fn.body[1]
    assert isinstance(first, ast.If) and ast.unparse(first.test) == "not _consensus(decision)"
    assert len(first.body) == 1 and isinstance(first.body[0], ast.Return)
    later = [ast.unparse(n) for n in fn.body[2:]]
    assert "debit = D(str(plan.amount))" in later
    assert "principal = (debit - gas) * factor" in later and "book.cash -= debit" in later
    assert "self._commit(book, now)" in later and "tokens_quote_raw" not in ast.unparse(fn)
    return first.lineno, ast.literal_eval(first.body[0].value)


async def probe():
    assert sha256(SEED.read_bytes()).hexdigest() == PIN
    ctx, view = runpy.run_path(str(SEED))["inputs"]()
    from core.voting_engine import VotingEngine
    from core.portfolio import Portfolio
    from agents.proof import route_risk
    assert ctx.reference_only and ctx.token.quote_full and ctx.token.quote_status == "verified"
    assert ctx.token.entry_quote_raw == 500000 and not route_risk(ctx.token, ctx.plan, ctx.now)
    decision, plan = await VotingEngine().evaluate(ctx.token, view, now=ctx.now)
    assert decision.binding == (ctx.token, plan) and plan == ctx.plan
    assert not decision.approved and not decision.vetoes and not decision.faults
    assert decision.yes == 9 and len(decision.votes) == 12
    assert {v["agent"] for v in decision.votes if v["vote"] == "NO"} == {
        "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
    original = deepcopy(decision)
    line, expected = first_guard()
    book = Portfolio(path=None, mode="mock")
    prior = book.snapshot()
    assert book.path is None and prior["mode"] == "mock"
    rejected = book.enter(ctx.token, plan, decision, ctx.now)
    assert rejected == expected == (False, "Missing required consensus or risk veto")
    assert decision == original and book.snapshot() == prior and not book.held()
    assert prior["cash"] == 10.0 and not prior["history"] and not prior["positions"]
    assert ctx.token.source != prior["mode"]
    return {"vote_time": ctx.now, "approved": decision.approved, "yes": decision.yes,
            "vetoes": list(decision.vetoes), "faults": list(decision.faults),
            "first_guard_line": line, "reason": rejected[1], "entered": rejected[0],
            "snapshot_unchanged": True, "decision_unchanged": True, "mode": prior["mode"],
            "cash_before_and_after": prior["cash"], "entry_raw": ctx.token.entry_quote_raw,
            "plan_usd": str(plan.amount), "gas_usd": str(plan.gas_usd),
            "budget_less_gas_before_factor_usd": str(Decimal(str(plan.amount))-Decimal(str(plan.gas_usd))),
            "later_mode_check_reached": False, "later_mode_matches": False}


def check():
    before = set(sys.modules)
    outcome = asyncio.run(probe())
    assert not any(n == "live" or n.startswith("live.") for n in set(sys.modules)-before)
    files = ("core/portfolio.py", "core/storage.py", "core/voting_engine.py", "agents/proof.py")
    for name in files:
        assert Path(sys.modules[name[:-3].replace("/", ".")].__file__).resolve() == STAGE/name
    return dict(inputs_sha256=PIN, result=outcome,
                staged_sha256={f: sha256((STAGE/f).read_bytes()).hexdigest() for f in files})


if __name__ == "__main__":
    evidence = check()
    if evidence != json.loads((HERE / "Refusal.json").read_bytes()):
        raise SystemExit("Reference decision or source changed")
    print("PASS", evidence["result"])
