"""Exercise the sealed quote coroutines on synthetic response bytes and virtual time."""
import __future__
import ast
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
from email.utils import formatdate, parsedate_to_datetime
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
from types import SimpleNamespace as Box
from weakref import WeakKeyDictionary

HERE = Path(__file__).resolve().parent
SCREEN = HERE.parents[1] / "steps/screen"
FIX = runpy.run_path(str(HERE / "exact_units/audit.py"))
U, W = FIX["U"], FIX["W"]
PINS = {
    "before": ("2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
               "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"),
    "strict": ("b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
               "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b"),
}


class Loop(asyncio.BaseEventLoop):
    """No sockets. Only advance to ready callbacks or to the next asyncio timer."""
    def __init__(self):
        super().__init__()
        self.seconds = 0.0
        self._selector = self
        self._clock_resolution = 1e-10
        self.ticks = 0

    def time(self):
        return self.seconds

    def select(self, timeout):
        self.ticks += 1
        assert self.ticks < 500 and timeout is not None and 0 <= timeout <= 20
        self.seconds += timeout
        return ()

    def _process_events(self, events):
        assert not events


@dataclass
class Candidate:
    mint: str
    pair: str
    source: str
    token_program: str
    quote_mint: str
    dex_id: str
    quote_status: str = ""
    quote_at: float = None
    exit_quote_at: float = None
    entry_quote_raw: int = None
    tokens_quote_raw: int = None
    return_quote_raw: int = None
    quote_full: bool = False
    quote_usdc_price: float = None
    impact_pct: float = None
    quote_pool: str = ""
    quote_mint_in_scope: str = ""


@dataclass
class Plan:
    amount: float = .5
    gas_usd: float = .02


class Error(Exception):
    pass


def url(value):
    assert value == "https://api.jup.ag/swap/v2/order"
    return Box(scheme="https", host="api.jup.ag", userinfo="", fragment="")


def checked(stage, name, pin):
    path = SCREEN / stage / name
    assert path.resolve() == path
    contents = path.read_bytes()
    assert sha256(contents).hexdigest() == pin
    return ast.parse(contents)


@lru_cache(None)
def code(variant):
    stage = "strict" if variant == "reserve" else variant
    entry, market = PINS[stage]
    selected = []
    for tree, names in (
        (checked(stage, "agents/proof.py", "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b"), {"impact_text"}),
        (checked(stage, "data/market_checks.py", market), {"Unavailable", "_request", "_unique", "_order_constant",
                                                         "_order_decimal", "QUOTE", "_LIMIT"}),
        (checked(stage, "data/entry_quotes.py", entry), {"_Pace", "_BridgeMismatch", "_raw", "_impact", "_route",
                  "_screen_metadata", "_reject_split_detour", "_leg", "clear_quote", "enrich_quotes",
                  "_GAP", "_BATCH_SECONDS", "_LEG_SECONDS", "_SLIP", "_RAYDIUM", "_DEXES", "_EXCLUDE"})):
        for n in tree.body:
            name = n.targets[0].id if isinstance(n, ast.Assign) else getattr(n, "name", "")
            if name in names:
                selected.append(n)
    if variant == "reserve":
        # Experimental additional refusal only. No replaced checks, waits or calls.
        leg, = [n for n in selected if getattr(n, "name", None) == "_leg"]
        handler, = [n for n in ast.walk(leg) if isinstance(n, ast.ExceptHandler)
                    and ast.unparse(n.type) == "_BridgeMismatch"]
        pos, = [i for i, n in enumerate(handler.body) if ast.unparse(n).startswith("pace.next_alternate = ")]
        handler.body.insert(pos, ast.parse(
            "if _reserve(c, start + (2 if entry is None else 1)*_LEG_SECONDS, deadline): raise").body[0])
    module = ast.Module(selected, [])
    assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(module))
    return compile(module, "<isolated frozen public quote functions>", "exec",
                   flags=__future__.annotations.compiler_flag, dont_inherit=True)


def fixtures():
    result = {}
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    for offset, key in enumerate("ABC"):
        example = FIX["factory"]("cp")
        # Consistent per-candidate identity on every leg. Distinct target pools.
        def relabel(x):
            if type(x) is dict:
                return {k:relabel(v) for k, v in x.items()}
            if type(x) is list:
                return [relabel(v) for v in x]
            if type(x) is str and x.startswith("1"*31):
                return x[:-1] + alphabet[alphabet.index(x[-1])+offset*10]
            return x
        d = relabel(example)
        # A normal first buy uses a v4 bridge. The alternate uses CP.
        d["normal"] = json.loads(json.dumps(d["retry"]))
        info = d["normal"]["routePlan"][0]["swapInfo"]
        info["label"] = "Raydium"
        info["ammKey"] = d["sale"]["routePlan"][-1]["swapInfo"]["ammKey"]
        result[key] = d
    return result


class Client:
    params, auth, headers = {}, None, {}

    def __init__(self, clock, queue, modes, delays):
        self.clock, self.queue = clock, queue
        self.modes, self.delays = modes, delays
        self.calls, self.status, self.held = [], {}, []
        self.cases = fixtures()
        self.names = {v["candidate"]["mint"]:k for k, v in self.cases.items()}

    def build_request(self, method, endpoint):
        assert method == "GET" and url(endpoint).host == "api.jup.ag"
        return Box(headers={})

    def reserve(self, c, finish, deadline):
        key = self.names[c.mint]
        prior = self.queue[:self.queue.index(key)]
        if self.held:
            # Forfeit the unused optional attempt in this synthetic trio.
            # Do not move the next batch's retry timer or request a substitute.
            return True
        # Restrict the experiment to the middle candidate after a known contradiction.
        if len(prior) == 1 and self.status[prior[0]] == "entry conflicting route percentage" and finish + 9 > deadline:
            self.held.append(key)
            return True
        return False

    @asynccontextmanager
    async def stream(self, method, parsed, **options):
        assert method == "GET" and parsed.host == "api.jup.ag" and options["timeout"] == 4
        assert options["follow_redirects"] is False and options["auth"] is None
        p = options["params"]
        buying = p["inputMint"] == U
        key = self.names[p["outputMint" if buying else "inputMint"]]
        phase = "buy" if buying else "sale"
        if p["excludeDexes"].endswith(",Raydium,Raydium CLMM"):
            phase += "_retry"
        mode, f = self.modes[key], self.cases[key]
        assert p["slippageBps"] == "74" and p["amount"] == ("500000" if buying else "992600")
        item = [key, phase, round(self.clock.time(), 6)]
        self.calls.append(item)
        assert self.clock.time() < 20 and len(self.calls) <= 7
        latency = self.delays.get((key, phase), self.delays.get(key, self.delays.get("*", .1)))
        # A synthetic body may consume more than four seconds in total while
        # each operation stays below four. The original 4.5 s guard still runs.
        async def chunks(size):
            assert size == 16384
            await asyncio.sleep(latency / 2)
            item.append(round(self.clock.time(), 6))
            yield body
        await asyncio.sleep(latency / 2)
        if phase == "buy":
            detour = mode in ("retry", "detour_conflict", "bad_retry", "retry_429", "bad_sale")
            message = f["first" if detour else "normal"]
            if mode in ("conflict", "detour_conflict"):
                message["routePlan"][0]["percent"] = 99.99
        elif phase == "buy_retry":
            message = f["retry"]
            if mode in ("detour_conflict", "bad_retry"):
                message["priceImpact"] = 1.02
        else:
            message = f["sale"]
            if mode == "conflict":
                message["routePlan"][0]["swapInfo"]["ammKey"] = f["retry"]["routePlan"][0]["swapInfo"]["ammKey"]
            if mode == "bad_sale":
                message["otherAmountThreshold"] = "1"
            if mode == "clean_floor":
                message["routePlan"][-1]["swapInfo"]["outAmount"] = message["outAmount"] = "520000"
                message["otherAmountThreshold"] = "516152"
            if mode == "sale_retry":
                hop = message["routePlan"][-1]["swapInfo"]
                hop["label"] = "Pump.fun Amm" if phase == "sale" else "Raydium CP"
                hop["ammKey"] = f["retry"]["routePlan"][0]["swapInfo"]["ammKey"]
                hop["outAmount"] = message["outAmount"] = "520000"
                message["otherAmountThreshold"] = "516152"
        assert message["inAmount"] == p["amount"] and message["inputMint"] == p["inputMint"]
        assert message["outputMint"] == p["outputMint"]
        if mode == "nonfinite" and phase == "buy":
            message["unused"] = float("nan")
        body = json.dumps(message, separators=(",", ":")).encode()
        if mode == "duplicate" and phase == "buy":
            body = b'{"router":"metis",' + body[1:]
        status = 429 if mode == "429" or (mode == "retry_429" and phase == "buy_retry") else 200
        if status == 429:
            item.append(round(self.clock.time(), 6))
        yield Box(status_code=status, headers={"date":formatdate(1700000000 + self.clock.time(), usegmt=True),
                  "content-length":str(len(body)), "retry-after":"60"}, aiter_bytes=chunks)


def replay(variant, *, modes, delays=None, order="ABC", alternate=0, due=0):
    assert sorted(order) == list("ABC") and set(modes) == set(order)
    loop = Loop()
    client = Client(loop, order, modes, delays or {})
    ns = dict(__name__="__main__", asyncio=asyncio, dataclass=dataclass, field=field, replace=replace, json=json,
              re=re, Decimal=Decimal, localcontext=localcontext, Candidate=Candidate, Plan=Plan,
              time=Box(monotonic=loop.time, time=lambda:1700000000+loop.time()),
              httpx=Box(URL=url, HTTPError=Error, InvalidURL=Error), parsedate_to_datetime=parsedate_to_datetime,
              route_preview=Box(ImpactLimit=Error), TOKEN_PROGRAM=client.cases["A"]["candidate"]["token_program"],
              TOKEN_2022="token2022", USDC=U, WSOL=W, MAX_ENTRY=Decimal("1.00"), MAX_SLIPPAGE_PCT=1.,
              _PACING=WeakKeyDictionary(), _COOL=WeakKeyDictionary(), mint_address=FIX["_address"],
              _reserve=client.reserve)
    exec(code(variant), ns)
    ns["_impact_text"] = ns["impact_text"]
    ns["_PACING"][client] = pace = ns["_Pace"](due=due, next_alternate=alternate)
    assert ns["_GAP"] == 2.1 and ns["_LEG_SECONDS"] == 4.5 and ns["_BATCH_SECONDS"] == 20
    complete = []
    minima = {}
    async def candidate(key):
        c = Candidate(**client.cases[key]["candidate"])
        result = await ns["enrich_quotes"](client, c, Plan())
        client.status[key] = result.quote_status
        if result.quote_full:
            assert result.quote_pool == c.pair and result.quote_mint_in_scope == c.mint
            assert result.entry_quote_raw == 500000 and result.tokens_quote_raw == 992600
            assert result.return_quote_raw > 0 and result.quote_status == "verified"
            if result.impact_pct <= 1:
                complete.append(key)
                minima[key] = result.return_quote_raw
        else:
            assert result.return_quote_raw is result.entry_quote_raw is result.tokens_quote_raw is None
    async def run():
        await asyncio.gather(*(candidate(k) for k in order))
        assert not pace.lock.locked() and asyncio.all_tasks() == {asyncio.current_task()}
    try:
        loop.run_until_complete(run())
        assert loop.time() <= 20 and len(client.status) == 3
        assert all(b[2] - a[2] >= 2.099999 for a,b in zip(client.calls, client.calls[1:]))
        assert sum("retry" in s[1] for s in client.calls) <= 1
        return dict(calls=client.calls, n=len(client.calls), status=client.status, complete=complete, minima=minima,
                    end=round(loop.time(), 6), next_alternate=round(pace.next_alternate, 6), held=client.held)
    finally:
        loop.close()
