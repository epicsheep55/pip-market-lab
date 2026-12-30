"""PIP-429. Two synthetic response bodies in memory. No provider or signing interface."""
from __future__ import annotations
import ast
from copy import copy
from dataclasses import replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent


def pinned(f, digest):
    data = f.read_bytes()
    if f.resolve() != f or sha256(data).hexdigest() != digest:
        raise RuntimeError("changed source")
    return data


def lab(name, digest):
    f = HERE.parent / name
    pinned(f, digest)
    return runpy.run_path(str(f))


ADAPTER = lab("round57/adapter.py", "b3b7a65f55a0419829fcdcab73f38f8fc5d854da06fc922939f4469500a0ef83")
VOTER = lab("round59/isolated.py", "ed03fedead3983ed68cf448a67391ceb758051d145fa5f0cb51d03a6a4c76b7e")
PINS = ADAPTER["ARCHIVE"]["pins_sha256"]
K = lab("round49/fixtures.py", PINS["fixtures.py"])
BASE = json.loads(ADAPTER["checked"]("round49", "Pins.json", PINS["Pins.json"]))["clean"]
SH = ADAPTER["OLD"]
seal, fixture = SH["seal"], K["fixture"]
E = VOTER["E"]
Hold = SH["Hold"]
FACTS = ("quote_at", "exit_quote_at", "entry_quote_raw", "tokens_quote_raw", "return_quote_raw",
         "impact_pct", "quote_pool", "quote_mint_in_scope", "quote_full", "quote_usdc_price", "quote_status")


def compile_extract():
    """Retain validation and publication. Replace only transport, waiting and the clock."""
    strict = VOTER["SCREEN"] / "data"
    source = ast.parse(pinned(strict / "entry_quotes.py",
        "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496"))
    checks = ast.parse(pinned(strict / "market_checks.py",
        "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b"))
    def at(tree, *nums):
        statements = {n.lineno:n for n in ast.walk(tree) if isinstance(n, (ast.stmt, ast.ExceptHandler))}
        return [statements[i] for i in nums]
    parsed = [n for n in checks.body if getattr(n, "name", "") in ("_unique", "_order_constant", "_order_decimal")]
    assert len(parsed) == 3
    nodes = parsed + at(source, 26,27,56,86,93,137,178,267,431)
    leg = ast.parse("def validate(c,src,dst,raw,labels,data,at): pass").body[0]
    # Both controls use the regular bridge and the same route. There is no
    # alternate path and an echo mismatch is rejected before bridge handling.
    leg.body = at(source,376,379,382,385,386,387,389,393,395,427,428)
    build = ast.parse("def translate(c,plan,read,now,narrow_bridge=False,point='',usdc=None): pass").body[0]
    build.body = at(source,454,455,458,462,465,466,468,469)
    body = at(source,480,481,486,489,490,495,499)
    for assignment in (body[1],body[4]):
        call = assignment.value.value
        assert isinstance(assignment.value, ast.Await) and call.func.id == "_leg"
        assert len(call.args) == 6
        assignment.value = ast.Call(ast.Name("read", ast.Load()), call.args[2:]+[ast.Name("labels",ast.Load())], [])
    build.body.append(ast.Try(body, at(source,507,512), [], []))
    module = ast.fix_missing_locations(ast.Module(nodes+[leg,build], []))
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom,ast.Await,ast.AsyncFunctionDef)) for n in ast.walk(module))
    # The permitted empty-program branch is fixed for these two invented inputs.
    # Sentinels cannot select another token program.
    env=dict(Decimal=Decimal, localcontext=localcontext, replace=replace, re=re, Unavailable=Hold,
        mint_address=SH["P"]["address"], USDC=SH["USDC"], WSOL=SH["SOL"], Plan=E["Plan"],
        MAX_ENTRY=E["MAX_ENTRY"], MAX_SLIPPAGE_PCT=E["MAX_SLIPPAGE_PCT"], _impact_text=E["impact_text"],
        TOKEN_PROGRAM=object(), TOKEN_2022=object())
    exec(compile(module, "<isolated public body and summary checks>", "exec"), env)
    return env


SOURCE = compile_extract()


def project(t, reference=False):
    c = t["candidates"][0]
    assert (c["buy"], c["sale"]) == (0,1)
    ctx = VOTER["planned"](reference=reference)
    token = E["Candidate"](**vars(ctx.token))
    token = replace(token, mint=c["mint"], pair=c["pool"], quote_mint=SH["SOL"], token_program="",
                    migration_pool=c["pool"], migration_mint=c["mint"])
    assert token.token_program == "" and ctx.plan.amount == .50
    events = iter(t["events"][:2])
    def read(token, src, dst, raw, labels):
        ev = next(events)
        if type(ev["code"]) is not int or ev["code"] != 200 or type(ev["body"]) is not bytes:
            raise Hold("no response")
        data = json.loads(ev["body"], object_pairs_hook=SOURCE["_unique"],
                          parse_float=SOURCE["_order_decimal"], parse_constant=SOURCE["_order_constant"])
        return SOURCE["validate"](token,src,dst,raw,labels,data,990+ev["start_ms"]/1000)
    now = 990 + t["events"][1]["end_ms"]/1000
    ctx.token = SOURCE["translate"](token, E["Plan"](**vars(ctx.plan)), read, now)
    return ctx


def summary(ctx):
    return tuple((type(getattr(ctx.token,k)),getattr(ctx.token,k)) for k in FACTS)


def overlay(actual, supplied):
    """Test-only fabrication. Only these 11 fields are replaced. Never call this in the guard."""
    out = copy(actual)
    out.token = replace(actual.token, **{k:getattr(supplied.token,k) for k in FACTS})
    return out


def bound(t, supplied):
    """Only attribute the summary to the separately pinned original fixture, never grant credit."""
    try:
        rows = ADAPTER["adapt"](t, BASE)["rows"]
        if not rows or rows[0]["body_ok"] is not True:
            return False
        actual = project(t)
        return (actual.token.quote_full is True and summary(actual) == summary(supplied)
                and type(supplied.token.mint) is type(supplied.token.pair) is str
                and supplied.token.mint == actual.token.quote_mint_in_scope
                and supplied.token.pair == actual.token.quote_pool
                and type(supplied.plan.amount) is float and supplied.plan.amount == actual.plan.amount)
    except SH["ERRORS"]:
        return False


def rewritten(t):
    """One byte, sale response echo only. No event metadata is updated."""
    event = t["events"][1]
    marker = b'"inAmount":"992600"'
    assert event["body"].count(marker) == 2
    event["body"] = event["body"].replace(marker, b'"inAmount":"992601"', 1)
    return t


def examine(t, pin):
    """Compare native publication to a deliberately supplied copy of the clean summary."""
    out = dict(kept=False, emitted=False, emitted_vote=None, copied_vote=None, body_bound=False,
               admissible=False, live_authority=False, verified_trades=0, official_credit=0)
    try:
        if type(pin) is not str or pin != seal(t):
            return out
        rows = ADAPTER["adapt"](t,pin)["rows"]
        if not rows:
            return out
        out["kept"] = rows[0]["kept"]
        if (t["candidates"][0]["buy"],t["candidates"][0]["sale"]) != (0,1):
            return out
        clean = fixture()
        assert seal(clean) == BASE
        supplied, actual = project(clean), project(t)
        out["emitted"] = actual.token.quote_full is True
        out["emitted_vote"] = VOTER["vote"](actual)["vote"]
        fake = overlay(actual, supplied)
        assert summary(fake) == summary(supplied)
        out["copied_vote"] = VOTER["vote"](fake)["vote"]
        out["same_summary"] = summary(actual) == summary(supplied)
        out["body_bound"] = bound(t, supplied)
        return out
    except SH["ERRORS"]:
        return out
