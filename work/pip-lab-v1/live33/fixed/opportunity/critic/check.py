"""Offline public price parsing and mark selection. No application imports."""
import ast
from decimal import Decimal
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace as Box

ROOT = Path(__file__).resolve().parents[3] / "operator/trial02"
SLOT = 10000


def isolated():
    env = dict(math=math, re=re, Decimal=Decimal, json=json, mint_address=lambda m: m in "SUC",
               WSOL="S", USDC="U", QUOTE="quote", PRICE="prices", url="prices")
    for path, names in (("agents/common.py", ("number",)), ("data/feeds.py", ("_num",)),
                        ("data/route_preview.py", ("priced",)), ("core/health.py", ("_jupiter_marks",)),
                        ("data/market_checks.py", ("_unique", "usd_quotes"))):
        parsed = ast.parse((ROOT / path).read_text(encoding="utf-8-sig"))
        parts = [n for n in parsed.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and n.name in names]
        assert len(parts) == len(names)
        parts.insert(0, ast.parse("from __future__ import annotations").body[0])
        exec(compile(ast.Module(body=parts, type_ignores=[]), path, "exec"), env)
    functions = {n.name: n for n in parsed.body if isinstance(n, ast.AsyncFunctionDef)}
    loads, = [n for n in ast.walk(functions["_request"]) if isinstance(n, ast.Call)
              and ast.unparse(n.func) == "json.loads"]
    screen = functions["screen"]
    marks, = [n.value for n in screen.body if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == "marks"]
    rounding, = [n for n in ast.walk(screen) if isinstance(n, ast.JoinedStr)
                 and "Jupiter USD" in ast.unparse(n)]
    label, = [n.value for n in ast.walk(screen) if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == "label" and isinstance(n.value, ast.IfExp)]
    for name, expr in (("decode", loads), ("marks", marks), ("rounding", rounding), ("label", label)):
        env[name] = compile(ast.Expression(expr), name, "eval")
    return env


def read(env, body, slot=SLOT):
    async def fixture(client, method, endpoint, **kwargs):
        assert client is None and method == "GET" and endpoint == "prices"
        assert kwargs == dict(ttl=60, params={"ids": "S,U,C"})
        return eval(env["decode"], env | {"body": body})

    env["_request"] = fixture
    job = env["usd_quotes"](None, ["C"])
    try:
        job.send(None)
    except StopIteration as done:
        scope = env | dict(raw_marks=done.value, slot=slot, candidates=[Box(mint="C")])
    else:
        job.close()
        raise AssertionError("Unexpected suspension")
    scope["marks"] = marks = eval(env["marks"], scope)
    label = eval(env["label"], scope)
    rounded = eval(env["rounding"], scope | dict(c=Box(mint="C"))) if "C" in marks else None
    return marks, label, rounded


def body(usdc="1", block="10000", candidate="1.0000001"):
    return ('{"U":{"usdPrice":' + usdc + ',"blockId":' + block + '},'
            '"C":{"usdPrice":' + candidate + ',"blockId":10000},'
            '"S":{"usdPrice":10,"blockId":10000}}')


def verify():
    env = isolated()
    for offset in (-181, -180, 0, 96, 97):
        marks, label, _ = read(env, body(block=str(SLOT + offset)))
        assert ("U" in marks) == (-180 <= offset <= 96)
        assert env["_jupiter_marks"](label) == (True, False)
    assert read(env, body(), None) == ({}, "waiting for finalized slot", None)
    for block in ("true", '"10000"', "10000.0", "0", str(2**64), "null"):
        assert "U" not in read(env, body(block=block))[0]
    for price in ("false", '"1"', "1e400", "0", "-1", "null"):
        assert "U" not in read(env, body(usdc=price))[0]
    c = Box(mint_decimals=6, price=1.0)
    assert read(env, body(usdc="1.1"))[1] == "3/3 USD marks"
    assert not env["priced"](c, 1.1)
    a = read(env, body())
    b = read(env, body(candidate="1.0000004"))
    assert a[1:] == b[1:] == ("3/3 USD marks", "Jupiter USD 1") and a[0]["C"] != b[0]["C"]
    for raw in ("1.005000000000000001", "0.994999999999999999"):
        mark = read(env, body(usdc=raw))[0]["U"]
        assert not Decimal(".995") <= Decimal(raw) <= Decimal("1.005")
        assert env["priced"](c, mark) and mark in (.995, 1.005)
        assert env["_num"](raw, .995, 1.005) == mark
    assert env["_num"]("0.99999999999999999", 1e-20, 1e10) == 1.0
    return dict(offset_window=[-180, 96], invalid_scalar_or_block=12, no_slot_marks=0,
                rounded_collision=a[2], out_of_band_decimal_collisions=2,
                full_count_without_in_band_rate=True)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
