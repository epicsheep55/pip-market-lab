"""Reference-only vote ceiling on the untouched trial02 standard roster."""
import ast
import asyncio
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[2] / "operator" / "trial02"
LOCKED = {"POSITION_SIZER": "position_sizer", "SNIPER_EXEC": "sniper_exec",
          "EXIT_MANAGER": "exit_manager"}
FIXTURE_PIN = "1f1ab523849e819b2e9605a8528f1d7b76f53d602158481e7a6c97edecd73391"
# Artificial agreed quantities. The candidate carries the entry size and both minima.
# case, depth, capital, input USDC, buy output, token minimum, sell output, USDC minimum
CASES = (("fixed_50", 30000, None, 500000, 515000, 511138, 518891, 515000),
         ("fixed_75", 75000, None, 750000, 750000, 744375, 758186, 752500),
         ("retained_82", 100000, "8.20", 820000, 820000, 813850, 825188, 819000))


def branch_lines():
    """Check each top-level reference branch exits with a literal negative vote."""
    tree = ast.parse((STAGE / "agents/trade.py").read_text(encoding="utf-8"))
    found = {}
    for role, fn in LOCKED.items():
        target, = [node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                   and node.name == fn]
        branch, = [stmt for stmt in target.body if isinstance(stmt, ast.If)
                   and ast.unparse(stmt.test) == "ctx.reference_only"]
        for stmt in target.body[:target.body.index(branch)] + branch.body[:-1]:
            assert not any(isinstance(node, ast.Return) for node in ast.walk(stmt))
        ret = branch.body[-1]
        assert isinstance(ret, ast.Return) and isinstance(ret.value, ast.Call)
        assert ast.unparse(ret.value.func) == "vote"
        assert ast.literal_eval(ret.value.args[0]) == role
        assert ast.literal_eval(ret.value.args[1]) is False
        found[role] = [branch.lineno, ret.end_lineno]
    return found


async def direct():
    """Compare actual registered ballots and VotingEngine on favorable artificial data."""
    assert sha256((HERE / "fixture.py").read_bytes()).hexdigest() == FIXTURE_PIN
    api = runpy.run_path(str(HERE / "fixture.py"))
    from agents.market import tech_setup
    from agents.registry import VOTERS
    from agents.proof import route_risk
    from core.models import AGENTS, APPROVALS, VETOES
    from core.voting_engine import VotingEngine
    assert len(AGENTS) == len(set(AGENTS)) == 12 and set(VOTERS) == set(AGENTS)
    assert APPROVALS == 10 and VETOES == {"RUG_GUARD", "MACRO_CHIEF"}
    for role, fn in LOCKED.items():
        assert (VOTERS[role].__module__, VOTERS[role].__name__) == ("agents.trade", fn)
    rows = []
    for case, depth, capital, raw, buy_out, tokens, sell_out, back in CASES:
        view = api["reference"](capital)
        assert all(view[k] is False for k in ("connected", "authorized", "armed", "pending"))
        assert view["positions"] == view["stale"] == [] and view["reference_only"] is True
        ctx = api["fixture"](
            quoted=True, liquidity=depth, capital=capital, tokens_quote_raw=tokens,
            returned=back, closes=(.97, .98, 1.), change_5m=2., whale_net_usd=1000.,
            whale_dominance_pct=35., flow_wallets=20, seller_wallets=4,
            dev_prior_launches=3, dev_at=990, buys_5m=15, sells_5m=10,
            volume_windows=4, volume_median_5m=1000., volume_5m=2000.,
            buy_share_pct=60., wash_pct=5., x_at=990, x_mentions=20,
            x_independent=15, x_velocity_pct=30., x_bot_pct=3., tg_at=990,
            tg_mentions=20, tg_independent=15, tg_velocity_pct=30., tg_bot_pct=3.,
            tg_forwarded=0, tg_x_copies=0)
        assert ctx.reference_only and ctx.market is None and ctx.token.entry_quote_raw == raw
        assert (ctx.token.price, ctx.token.mint_decimals, ctx.token.quote_usdc_price) == (1., 6, 1.)
        assert (ctx.now, ctx.token.quote_at, ctx.token.exit_quote_at) == (1000, 993, 999)
        assert (ctx.token.tokens_quote_raw, ctx.token.return_quote_raw) == (tokens, back)
        assert ctx.plan.amount == raw / 1_000_000 and not route_risk(ctx.token, ctx.plan, ctx.now)
        trigger = await tech_setup(ctx)
        assert trigger["vote"] == "YES" and trigger["agent"] not in VOTERS
        ballots = tuple([await VOTERS[name](ctx) for name in AGENTS])
        result, plan = await VotingEngine().evaluate(ctx.token, view, now=ctx.now)
        assert plan == ctx.plan and ballots == result.votes
        no = {b["agent"] for b in ballots if b["vote"] == "NO"}
        assert no == set(LOCKED) and result.yes == len(AGENTS)-len(LOCKED), ballots
        assert not result.vetoes and not result.faults and not result.approved
        sniper = next(b for b in ballots if b["agent"] == "SNIPER_EXEC")
        assert sniper["reason"].startswith("Trigger met") and "Two-way quote checked" in sniper["reason"]
        # Change just the recent closes and check both trigger directions.
        flat = replace(ctx, token=replace(ctx.token, closes=(1., 1., 1.)))
        assert (await tech_setup(flat))["vote"] == "NO"
        for role in LOCKED:
            vote = await VOTERS[role](flat)
            assert vote["vote"] == "NO"
            if role == "SNIPER_EXEC":
                assert vote["reason"].startswith("Trigger not met")
        rows.append(dict(case=case, profile=ctx.limits.mode, entry_raw=raw, buy_out=buy_out,
                         tokens_raw=tokens, sell_out=sell_out, returned_raw=back, vote_at=ctx.now,
                         quote_at=ctx.token.quote_at, exit_quote_at=ctx.token.exit_quote_at,
                         trigger=trigger["vote"], yes=result.yes, no=sorted(no),
                         approved=result.approved, faults=list(result.faults), vetoes=list(result.vetoes),
                         flat_trigger_three_no=True))
    return rows


def check():
    staged = ("agents/trade.py", "agents/common.py", "agents/market.py", "agents/registry.py",
              "agents/strength.py", "agents/proof.py", "agents/risk.py", "core/limits.py",
              "core/voting_engine.py", "core/models.py", "core/pipeline.py")
    before = set(sys.modules)
    lines = branch_lines()
    rows = asyncio.run(direct())
    assert not any(k == "live" or k.startswith("live.") for k in set(sys.modules) - before)
    for name in staged:
        if name != "core/pipeline.py":
            key = name[:-3].replace("/", ".")
            assert Path(sys.modules[key].__file__).resolve() == STAGE / name
    return {"fixture_sha256": FIXTURE_PIN, "reference_no_lines": lines,
            "standard_roster": 12, "required": 10, "ceiling": 12-len(lines),
            "synthetic": rows, "sha256": {s: sha256((STAGE/s).read_bytes()).hexdigest() for s in staged}}


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "CeilingWitness.json").read_bytes()):
        raise SystemExit("Source or ballot result changed")
    print("PASS", [(r["case"], r["yes"], r["approved"]) for r in result["synthetic"]])
