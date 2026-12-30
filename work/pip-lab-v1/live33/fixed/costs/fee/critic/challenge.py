"""Inert ballot and gate checks on selected, pinned trial02 definitions only."""

import ast
import __future__
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as NS


def _isolate():
    folder = Path(__file__).resolve().parents[4] / "operator"
    pins = json.loads((folder / "trial02.json").read_bytes())
    env = dict(__name__="__main__", Decimal=Decimal, localcontext=localcontext,
               dataclass=dataclass, field=field, replace=replace)

    def tree(source):
        data = (folder / "trial02" / source).read_bytes()
        if sha256(data).hexdigest() != pins[source]:
            raise ValueError("staged source changed: " + source)
        return ast.parse(data, filename=source)

    files = {
        "core/models.py": "ROLE_NAMES AGENTS VETOES APPROVALS GAS_USD SWAP_FEE_PCT MAX_SLIPPAGE_PCT Plan Decision",
        "core/limits.py": "MIN_ENTRY MAX_ENTRY FLOOR",
        "agents/common.py": "number fresh vote missing",
        "agents/proof.py": "QUOTE_TTL MIGRATION_TTL migration_problem count quote_problem quoted_costs route_risk",
        "agents/trade.py": "_in_range _round_trip_gap estimated_round_trip_ok exit_manager",
        "agents/risk.py": "macro_chief",
        "agents/strength.py": "REQUIRED qualified",
        "core/voting_engine.py": "valid tally",
    }
    for path, fields in files.items():
        needed = set(fields.split())
        nodes = []
        for node in tree(path).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                name = getattr(node.targets[0], "id", None)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = node.name
            else:
                continue
            if name in needed:
                nodes.append(node)
                needed.remove(name)
        if needed:
            raise AssertionError((path, needed))
        unit = ast.Module(body=nodes, type_ignores=[])
        exec(compile(unit, path, "exec", flags=__future__.annotations.compiler_flag), env)

    # Evaluate only pure predicates, never the functions that place orders.
    def checks(source):
        found = [n for n in ast.walk(tree(source)) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == "estimated_round_trip_ok"]
        return [compile(ast.Expression(n), source, "eval")
                for n in sorted(found, key=lambda n: n.lineno)]

    portfolio, = checks("core/portfolio.py")
    before, after = checks("live/admission.py")
    return env, portfolio, before, after


def _synchronous(coro):
    # Both selected ballot functions are async with no I/O or awaits.
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    finally:
        coro.close()
    raise AssertionError("unexpected suspended ballot")


def tests() -> dict:
    env, portfolio, before, after = _isolate()
    limits = NS(min_entry=env["MIN_ENTRY"], max_entry=env["MAX_ENTRY"], floor=env["FLOOR"])
    vote, tally, qualified = env["vote"], env["tally"], env["qualified"]
    Plan = env["Plan"]
    token = NS(quote_full=True, quote_status="verified", pair="P", quote_pool="P",
               mint="T", quote_mint_in_scope="T", quote_at=100, exit_quote_at=102,
               entry_quote_raw=500000, tokens_quote_raw=100, return_quote_raw=515000,
               impact_pct=0.25, quote_usdc_price=None, price=1,
               btc_change_pct=0, sol_change_pct=0, volatility_pct=1, macro_at=100,
               migration_verified=True, migration_pool="P", migration_mint="T",
               migration_source="fixture", migration_at=100, dex_id="pumpswap")
    checks = 0

    def require(ok):
        nonlocal checks
        if not ok:
            raise AssertionError(("stage check", checks + 1))
        checks += 1

    def cast(plan, reference=False):
        context = NS(token=token, limits=limits, now=104, plan=plan, equity=10, cash=10,
                     stale=False, halted=False, positions=0, reference_only=reference)
        # Hold ten other votes fixed to isolate the two actual staged ballots.
        result = {agent: vote(agent, True, 90, "synthetic") for agent in env["AGENTS"]}
        for key in ("exit_manager", "macro_chief"):
            v = _synchronous(env[key](context))
            result[v["agent"]] = v
        return result

    def estimate(predicate, plan, principal="0.50"):
        return eval(predicate, env, dict(plan=plan, principal=Decimal(principal), limits=limits))

    low, high = Plan(.5, .1, .01), Plan(.5, .5, .01)
    require(env["VETOES"] == {"RUG_GUARD", "MACRO_CHIEF"})
    require(len(env["AGENTS"]) == 12 and env["APPROVALS"] == 10)
    require("EXIT_MANAGER" in env["REQUIRED"])
    approved = tally(list(cast(low).values()))
    require(approved.yes == 12 and approved.approved and qualified(approved))
    votes = cast(high)
    require(votes["MACRO_CHIEF"]["vote"] == "YES")
    require(votes["EXIT_MANAGER"]["vote"] == "NO")
    eleven = tally(list(votes.values()))
    require(eleven.yes == 11 and eleven.approved and not eleven.vetoes and not eleven.faults)
    require(not qualified(eleven))
    require(estimate(portfolio, low) and not estimate(portfolio, high))
    require(estimate(before, low) and not estimate(before, high))
    larger = Plan(.82, .1, .015)
    require(estimate(before, larger) and estimate(after, larger, "0.82"))
    require(not estimate(after, larger, "0.50"))
    second = dict(votes, SNIPER_EXEC=vote("SNIPER_EXEC", False, 0, "artificial second no"))
    ten = tally(list(second.values()))
    require(ten.yes == 10 and ten.approved and not ten.vetoes and not qualified(ten))
    for veto in ("RUG_GUARD", "MACRO_CHIEF"):
        changed = dict(votes, **{veto: vote(veto, False, 100, "synthetic risk refusal")})
        blocked = tally(list(changed.values()))
        require(blocked.yes == 10 and not blocked.approved and blocked.vetoes == (veto,))
    reference = cast(low, reference=True)
    require(reference["EXIT_MANAGER"]["vote"] == "NO" and estimate(before, low))
    require(not tally(list(votes.values()), ("artificial fault",)).approved)
    require(not tally([*votes.values(), votes["EXIT_MANAGER"]]).approved)
    return dict(checks=checks, synthetic=True, bare_yes=eleven.yes, bare_approval=eleven.approved,
                market_required_pass=qualified(eleven), portfolio_estimate=estimate(portfolio, high),
                initial_estimate=estimate(before, larger), resized_estimate=estimate(after, larger),
                verified_trades=0, live_authority=False)
