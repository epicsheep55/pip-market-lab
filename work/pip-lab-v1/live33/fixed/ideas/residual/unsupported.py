"""Reevaluate the exact half-dollar reference witness changing only two fields."""
import ast
import asyncio
from dataclasses import fields, replace
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
ORIGINAL = "2cd07ab8346d85a0c594256e3b77653517d072f93ecd6e2271edc3751669cb1c"


def inputs():
    path = HERE / "ceiling.py"
    source = path.read_bytes()
    assert sha256(source).hexdigest() == ORIGINAL
    frozen = runpy.run_path(str(path))
    assert sha256((HERE / "fixture.py").read_bytes()).hexdigest() == frozen["FIXTURE_PIN"]
    # Read the original literal arguments instead of maintaining a second candidate.
    call, = [node for node in ast.walk(ast.parse(source))
             if isinstance(node, ast.Call) and ast.unparse(node.func) == "api['fixture']"]
    _, depth, capital, raw, _, tokens, _, back = frozen["CASES"][0]
    names = dict(depth=depth, capital=capital, tokens=tokens, back=back)
    kwargs = {kw.arg: names[kw.value.id] if isinstance(kw.value, ast.Name)
              else ast.literal_eval(kw.value) for kw in call.keywords}
    helpers = runpy.run_path(str(HERE / "fixture.py"))
    ctx = helpers["fixture"](**kwargs)
    assert ctx.token.entry_quote_raw == raw == 500000
    return ctx, helpers["reference"](capital)


async def paired():
    ctx, view = inputs()
    from agents.market import tech_setup
    from core.voting_engine import VotingEngine
    changed = replace(ctx.token, quote_full=False, quote_status="unsupported")
    diff = sorted(f.name for f in fields(changed) if getattr(changed, f.name) != getattr(ctx.token, f.name))
    assert diff == ["quote_full", "quote_status"]
    assert (ctx.token.quote_full, ctx.token.quote_status) == (True, "verified")
    decisions, ballots = [], []
    engine = VotingEngine()
    for token in (ctx.token, changed):
        assert (await tech_setup(replace(ctx, token=token)))["vote"] == "YES"
        d, plan = await engine.evaluate(token, view, now=ctx.now)
        assert ctx.reference_only and plan == ctx.plan and not d.faults and not d.approved
        decisions.append(dict(status=token.quote_status, yes=d.yes, vetoes=list(d.vetoes),
                              trigger="YES", approved=d.approved))
        ballots.append({b["agent"]: b for b in d.votes})
    first, second = ballots
    locked = {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
    lost = {k for k in first if first[k]["vote"] != second[k]["vote"]}
    assert {k for k in first if first[k]["vote"] == "NO"} == locked
    assert lost == {"LIQUIDITY_WARDEN", "MACRO_CHIEF"}
    assert all(second[k]["vote"] == "NO" for k in locked | lost)
    assert all(second[k]["reason"] == "unsupported" for k in lost)
    assert all(first[k] == second[k] for k in first.keys() - locked - lost)
    assert [d["yes"] for d in decisions] == [9, 7]
    assert [d["vetoes"] for d in decisions] == [[], ["MACRO_CHIEF"]]
    return dict(ceiling_sha256=ORIGINAL, changed=diff, entry_raw=ctx.token.entry_quote_raw,
                retained_minima=[ctx.token.tokens_quote_raw, ctx.token.return_quote_raw],
                vote_at=ctx.now, no_both=sorted(locked), yes_to_no=sorted(lost), results=decisions)


def check():
    return asyncio.run(paired())


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE / "Unsupported.json").read_bytes()):
        raise SystemExit("Unsupported comparison changed")
    print("PASS", result["results"])
