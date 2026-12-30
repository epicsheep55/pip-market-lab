"""Synthetic UTC header transcripts. No sockets, clients, loop, or application imports."""
import ast
from dataclasses import dataclass
from decimal import Decimal
from email.utils import formatdate, parsedate_to_datetime
from hashlib import sha256
import json
import math
from pathlib import Path
from types import SimpleNamespace as NS


SOURCE = Path(__file__).resolve().parents[3] / "operator/trial01/data"
WALL, TICK, SECOND = 1_800_000_000, 1_000_000_000, 1_000_000_000


def _excerpt(file, pin, names):
    data = (SOURCE / file).read_bytes()
    assert sha256(data).hexdigest() == pin
    defs = [node for node in ast.parse(data.decode("utf-8-sig")).body
            if getattr(node, "name", None) in names]
    assert len(defs) == len(names)
    assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) for d in defs for n in ast.walk(d))
    return compile(ast.Module(defs, []), file, "exec")


def _staged():
    rate = _excerpt("reference_rate.py", "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
                    {"Stamp", "Proof", "_number", "_integer", "_observation", "_stamp", "capture"})
    request = _excerpt("market_checks.py", "3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76",
                       {"Unavailable", "_unique", "_request"})
    env = dict(Decimal=Decimal, dataclass=dataclass, math=math, parsedate_to_datetime=parsedate_to_datetime,
               _LIMIT=196608, _COOL={}, PRICE="price", QUOTE="other", USDC="unit",
               httpx=NS(URL=lambda name: NS(scheme="https", host=name, userinfo="", fragment=""),
                        HTTPError=ConnectionError, InvalidURL=ValueError))
    exec(rate, env)
    exec(request, env)
    return env


def _read(env, inputs, kind, *, offset=0, age="0", body_ns=0, extraction_ns=0, bad_date=False):
    """Synchronous transcript with an explicit virtual deadline at suspended EOF."""
    ns = 0
    headers = {}
    if age is not None:
        headers["age"] = age
    if offset is not None:
        headers["date"] = "invalid date" if bad_date else formatdate(WALL + offset, usegmt=True)

    class Body:
        status_code = 200

        async def __aenter__(self):
            self.headers = headers
            return self

        async def __aexit__(self, *args):
            return False

        async def aiter_bytes(self, size):
            nonlocal ns
            yield b'{"unit":{"usdPrice":1.000}}' if kind == "price" else b'{"result":{}}'
            ns = min(body_ns, deadline)
            if ns >= deadline:
                raise TimeoutError

    class Timing(Body):
        def __init__(self, seconds):
            nonlocal deadline
            deadline = int(seconds * SECOND)
            assert deadline == 4_500_000_000

    class Transcript:
        @staticmethod
        def stream(method, parsed, **options):
            assert parsed.host == kind and options["timeout"] == 4
            return Body()

    def parse(data, **kw):
        nonlocal ns
        if kind == "mint" or kw.get("parse_float") is Decimal:
            ns += extraction_ns
        return json.loads(data, **kw)

    deadline = None
    env.update(asyncio=NS(timeout=Timing), json=NS(loads=parse), _response_clock=lambda: TICK+ns,
               time=NS(monotonic=lambda: (TICK+ns)/SECOND, time=lambda: WALL+ns/SECOND))
    task = env["_request"](Transcript, "POST" if kind == "mint" else "GET", kind,
                           ttl=30 if kind == "mint" else 60, _inputs=inputs)
    try:
        task.send(None)
    except StopIteration:
        return "accepted", ns
    except env["Unavailable"] as exc:
        return str(exc), ns
    else:
        task.close()
        raise AssertionError("unexpected wait")


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    env, cases = _staged(), {}
    c = NS(mint="asset", pair="pool", dex_id="pumpswap", quote_mint="unit", token_program="token",
           mint_check="verified", mint_decimals=6, price=1., observed_at=WALL-1, source="live")

    def check(name, kind, admitted, bound, **options):
        inputs = {}
        other = "price" if kind == "mint" else "mint"
        assert _read(env, inputs, other)[0] == "accepted"
        status, ns = _read(env, inputs, kind, **options)
        assert (status == "accepted") == admitted == (kind in inputs), (name, status)
        valid = False
        if admitted:
            proof = env["capture"](c, cycle=1, slot=1000, block=1000, raw_usdc=inputs["raw"],
                                   price_clock=env["Stamp"](*inputs["price"]),
                                   mint_clock=env["Stamp"](*inputs["mint"]))
            valid = proof is not None
            wall, tick, age, date_age = inputs[kind]
            assert (wall, tick) == (WALL, TICK)
            remaining = ((30 if kind == "mint" else 60) - max(age, int(date_age))) * SECOND - ns
        assert valid == bound, (name, status, inputs)
        cases[name] = dict(kind=kind, status=status, admitted=admitted, captured=valid,
                           elapsed_ns=ns, stamp=list(inputs[kind]) if admitted else None,
                           ttl_left_ns=remaining if admitted else None)

    for kind, ttl in (("mint", 30), ("price", 60)):
        for offset in range(7):
            check(f"{kind}_ahead_{offset}", kind, offset <= 5, offset == 0, offset=offset)
        for age in (0, 30, 60):
            check(f"{kind}_age_{age}", kind, age <= ttl, age <= ttl, age=str(age))
        check(kind+"_date_limit", kind, True, True, offset=-ttl)
        check(kind+"_date_over", kind, False, False, offset=-ttl-1)
        check(kind+"_age_plus_ns", kind, False, False, age=str(ttl), body_ns=1)
        check(kind+"_body_exact", kind, True, True, age=str(ttl-1), offset=1-ttl, body_ns=SECOND)
        check(kind+"_body_over", kind, False, False, offset=1-ttl, body_ns=SECOND+1)
        check(kind+"_delayed", kind, True, True, age=str(ttl-1), body_ns=SECOND, extraction_ns=1)
        assert cases[kind+"_delayed"]["ttl_left_ns"] == -1
    check("before_deadline", "price", True, True, body_ns=4_499_999_999)
    check("deadline", "price", False, False, body_ns=4_500_000_000)
    check("missing_date", "price", False, False, offset=None)
    check("bad_date", "price", False, False, bad_date=True)
    for name, age, accepted in (("missing", None, True), ("positive_sign", "+1", True),
                                ("spaces", " 1 ", True), ("underscores", "1_0", True),
                                ("negative", "-1", False), ("duplicate", "0, 0", False),
                                ("decimal", "1.0", False), ("empty", "", False)):
        check("age_"+name, "price", accepted, accepted, age=age)
    return dict(checked=len(cases), admitted=sum(x["admitted"] for x in cases.values()),
                captured=sum(x["captured"] for x in cases.values()), cases=cases)


def edge():
    """Hold the provider's Date fixed and vary receipt by one binary64 step."""
    from types import FunctionType
    env = _staged()
    exact = 1_800_000_000.0
    fixed_date = 1_800_000_005
    cases = {}
    for label, wall in (("inside", math.nextafter(exact, math.inf)), ("exact", exact),
                        ("outside", math.nextafter(exact, -math.inf))):
        reader = FunctionType(_read.__code__, dict(_read.__globals__, WALL=wall))
        reader.__kwdefaults__ = _read.__kwdefaults__
        offset = fixed_date - wall
        assert wall + offset == fixed_date
        inputs = {}
        for kind in ("mint", "price"):
            status, ns = reader(env, inputs, kind, offset=offset)
            assert ns == 0 and (status == "accepted") == (offset <= 5)
            assert (kind in inputs) == (offset <= 5)
            if kind in inputs:
                assert inputs[kind] == (wall, TICK, 0, -offset)
                assert not env["_stamp"](env["Stamp"](*inputs[kind]), 30 if kind == "mint" else 60)
        cases[label] = dict(received=wall, ahead_seconds=offset, admitted="mint" in inputs,
                            captured=False)
    return cases
