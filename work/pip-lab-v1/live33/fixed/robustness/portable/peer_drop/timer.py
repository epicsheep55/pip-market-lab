"""One reference pair, no loop, cancellation, real waits or lab fixture dependencies."""
import ast
import asyncio
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as NS


SOURCE = Path(__file__).resolve().parents[3] / "operator/trial01/data/entry_quotes.py"
PIN = "bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1"


class Timer:
    """Pass as the excerpt's time and asyncio bindings, never patch global modules."""
    Lock = asyncio.Lock

    def __init__(self, queued_ms, early):
        self.now = 0.
        self.queued_ms, self.early = queued_ms, early
        self.waits, self.sent = [], []

    def monotonic(self):
        return self.now

    def time(self):
        return 1000 + self.now

    def timeout(self, seconds):
        assert seconds == 20
        return nullcontext()

    @asynccontextmanager
    async def queued(self):
        self.now += self.queued_ms / 1000
        yield

    async def sleep(self, delay):
        self.waits.append(round(delay * 1000))
        self.now += max(0., delay - (.001 if len(self.waits) <= self.early else 0.))

    async def request(self, client, method, endpoint, *, ttl, auth, params):
        assert method == "GET" and endpoint == "inert" and ttl == 8 and auth is None
        self.sent.append(round(self.now * 1000))
        self.now = round(self.now + .1, 9)
        return {"outAmount": "123"}


def _compile():
    raw = SOURCE.read_bytes()
    assert sha256(raw).hexdigest() == PIN
    names = {"_Pace", "_raw", "_reference_check", "_leg", "clear_quote", "enrich_quotes"}
    tree = ast.parse(raw.decode("utf-8-sig"))
    body = [x for x in tree.body if getattr(x, "name", None) in names or
            (isinstance(x, ast.Assign) and getattr(x.targets[0], "id", "") in {"_GAP", "_BATCH_SECONDS"})]
    assert len(body) == 8 and not any(isinstance(n, (ast.Import, ast.ImportFrom)) for x in body for n in ast.walk(x))
    return compile(ast.Module(body, []), "<timing>", "exec")


def case(code, queued_ms=0, early=0, guard_ms=0):
    t = Timer(queued_ms, early)
    client = type("Client", (), dict(params={}, auth=None, headers={}, build_request=lambda self, *_: self))()
    preview = NS(BUILD="inert", priced=lambda *_: True, eligible=lambda *_: True, placeholder=lambda: "point",
                 params=lambda *args: args, measure=lambda *args, **kw: (123, 0.), ImpactLimit=ArithmeticError)
    env = dict(asyncio=t, time=t, _request=t.request, field=field, dataclass=dataclass,
               Plan=NS, Candidate=NS, Decimal=Decimal, route_preview=preview, _COOL={}, _PACING={},
               _route=lambda *_: None, Unavailable=RuntimeError, MAX_ENTRY=.82, MAX_SLIPPAGE_PCT=1.,
               mint_address=lambda _: True, USDC="unit", WSOL="bridge", TOKEN_PROGRAM="token",
               TOKEN_2022="token2", replace=lambda c, **kw: NS(**(vars(c) | kw)))
    exec(code, env)
    env["_PACING"][client] = env["_Pace"](lock=t.queued())
    c = NS(source="live", mint="mint", pair="pool", quote_mint="unit", dex_id="pumpswap",
           token_program="token", quote_at=1, exit_quote_at=2, quote_full=True)
    checks = 0

    def guard(*_):
        nonlocal checks
        checks += 1
        if checks == 2:
            t.now = round(t.now + guard_ms / 1000, 9)
        return True

    task = env["enrich_quotes"](client, c, NS(amount=.50), preview=True, usdc=1., reference_guard=guard)
    try:
        task.send(None)
    except StopIteration as completed:
        result = completed.value
    else:
        task.close()
        raise AssertionError("unexpected external suspension")
    if not result.quote_full:
        assert result.quote_at is result.exit_quote_at is result.entry_quote_raw is result.return_quote_raw is None
    return dict(sent_ms=t.sent, waits_ms=t.waits, elapsed_ms=round(t.now*1000), status=result.quote_status)


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    code = _compile()
    r = {"once": case(code, early=1), "twice": case(code, early=2),
         "delayed": case(code, guard_ms=250), "last_ms": case(code, 17799),
         "deadline": case(code, 17800), "over": case(code, 17801), "no_room": case(code, 19999, guard_ms=1)}
    assert r["once"]["waits_ms"] == r["twice"]["waits_ms"] == [2000, 1]
    assert r["once"]["sent_ms"] == [0, 2100] and r["once"]["status"] == "verified"
    assert r["twice"]["sent_ms"] == [0] and r["twice"]["status"] == "exit reference pacing incomplete"
    assert r["delayed"]["sent_ms"] == [250, 2350]
    for i, name in enumerate(("last_ms", "deadline", "over")):
        assert r[name]["sent_ms"] == [17799+i, 19899+i] and r[name]["elapsed_ms"] == 19999+i
        assert r[name]["status"] == ("verified" if i == 0 else "exit quote timed out")
    assert r["no_room"]["sent_ms"] == [] and r["no_room"]["status"] == "entry quote timed out"
    return r
