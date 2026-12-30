"""Standard-library virtual loop. No sockets, sessions, users or external calls."""
import asyncio
import heapq
from dataclasses import dataclass, field, replace
from decimal import Decimal
from types import SimpleNamespace
import hashlib, ast, json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "operator"
TRIAL = SOURCE/"trial02"
MANIFEST = "b730ee2beff8ba2f4b5ef48ea1a803f35bfad87aac26382e8862853cbb57bed0"

class Clock(asyncio.BaseEventLoop):
    def __init__(self):
        super().__init__()
        self.elapsed=0.0
        self.rounds=0
    def time(self):
        return self.elapsed
    def _run_once(self):
        self.rounds+=1
        assert self.rounds<=200
        scheduled=self._scheduled
        while scheduled and scheduled[0].cancelled():
            heapq.heappop(scheduled)
        if not self._ready:
            assert scheduled,"clock deadlock"
            self.elapsed=max(self.elapsed,scheduled[0].when())
        while scheduled and scheduled[0].when()<=self.elapsed:
            handle=heapq.heappop(scheduled)
            if not handle.cancelled():
                self._ready.append(handle)
        for _ in range(len(self._ready)):
            handle=self._ready.popleft()
            if not handle.cancelled():
                handle._run()
    def wall(self):
        return 1000+self.time()

@dataclass(frozen=True)
class Plan:
    amount: float = .50

@dataclass(frozen=True)
class Candidate:
    mint: str
    source: str="live"
    pair: str="test pool"
    quote_mint: str="test quote"
    dex_id: str="pumpswap"
    token_program: str=""
    quote_at: float|None = 99
    exit_quote_at: float|None = 100
    entry_quote_raw: int|None = 1
    tokens_quote_raw: int|None = 1
    return_quote_raw: int|None = 1
    impact_pct: float|None = 0
    quote_pool: str="prior"
    quote_mint_in_scope: str="prior"
    quote_full: bool=True
    quote_usdc_price: float|None=1
    quote_status: str="prior"

class InertClient:
    params={}
    auth=None
    headers={}
    def build_request(self, method, name):
        assert method=="GET" and name=="artificial preview"
        return self

class Unavailable(Exception):
    pass

class ImpactLimit(Unavailable):
    pass

def source_text():
    manifest=(SOURCE/"trial02.json").read_bytes()
    assert hashlib.sha256(manifest).hexdigest()==MANIFEST
    files=json.loads(manifest)
    name="data/entry_quotes.py"
    raw=(TRIAL/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==files[name]
    return raw.decode("utf-8-sig").replace("\r\n","\n")

def source_calls(text, env):
    # Only original timing logic. No application imports or HTTP support.
    original=ast.parse(text)
    wanted={"_Pace","_raw","_leg","clear_quote","enrich_quotes"}
    if "def _reference_check(" in text:
        wanted.add("_reference_check")
    parameters={"_GAP","_BATCH_SECONDS","_LEG_SECONDS"}
    body=[]
    for node in original.body:
        if isinstance(node,(ast.ClassDef,ast.AsyncFunctionDef,ast.FunctionDef)) and node.name in wanted:
            body.append(node)
        elif isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id in parameters:
            body.append(node)
    assert len(body)==len(wanted)+len(parameters)
    code=compile(ast.Module(body=body,type_ignores=[]),"<timing excerpt>","exec")
    exec(code,env)
    assert (env["_GAP"],env["_BATCH_SECONDS"],env["_LEG_SECONDS"])==(2.1,20,4.5)
    return env

def variant(text):
    target="        return replace(empty, quote_at=at, exit_quote_at=back_at, entry_quote_raw=int(units),"
    assert text.count(target)==1
    return text.replace(target,"            if point and time.monotonic() >= deadline:\n                raise TimeoutError\n"+target)

def run_case(text, millis, *, tail=0, tail_at=6, residue=0, refuse=0, cool=False,
             fixture=None):
    loop=Clock()
    client=InertClient()
    dispatch=[]
    queue={}
    cooldown={}
    def measure(data, point, c, src, dst, raw, *, usdc):
        if len(dispatch)==tail_at:
            # The simulated clock has nanosecond resolution. The 80 ms case
            # must land exactly at 20 s without accumulated float drift.
            loop.elapsed=round(loop.elapsed+tail/1000,9)
        return (456789 if src=="test quote" else 499999), 0.0

    async def request(c, method, route, *, ttl, auth, params):
        assert route=="artificial preview" and method=="GET" and auth is None and ttl==8
        assert c is client
        _,src,dst,raw=params
        leg="entry" if src=="test quote" else "exit"
        symbol=dst if leg=="entry" else src
        assert raw==(500000 if leg=="entry" else 456789)
        dispatch.append([symbol,leg,round(loop.time()*1000)])
        async with asyncio.timeout(4.5):
            await asyncio.sleep(millis/1000)
            if len(dispatch)==refuse:
                if cool:
                    cooldown[client]={"api.jup.ag":loop.time()+60}
                raise Unavailable("rate limited" if cool else "HTTP 400")
        return {"outAmount":"500000"}

    preview=SimpleNamespace(BUILD="artificial preview",eligible=lambda *_:True,
                            priced=lambda *_:True,placeholder=lambda:"inert",
                            params=lambda *x:x,measure=measure,ImpactLimit=ImpactLimit)
    env=dict(asyncio=asyncio,dataclass=dataclass,field=field,replace=replace,
             Decimal=Decimal,Plan=Plan,Candidate=Candidate,Unavailable=Unavailable,
             time=SimpleNamespace(time=loop.wall,monotonic=loop.time),
             _PACING=queue,_COOL=cooldown,route_preview=preview,_request=request,
             _route=lambda *_:None,USDC="test quote",WSOL="test alternate",
             MAX_ENTRY=.82,MAX_SLIPPAGE_PCT=.75,TOKEN_PROGRAM="token",TOKEN_2022="token2",
             mint_address=lambda _:True)
    source_calls(text,env)
    queue[client]=env["_Pace"](due=residue/1000)
    async def batch():
        def options(name):
            return {} if fixture is None else fixture(name,loop)
        return await asyncio.gather(*(env["enrich_quotes"](client,Candidate(name),Plan(),
                                    preview=True,usdc=1.0, **options(name))
                                    for name in ("one","two","three")))
    try:
        result=loop.run_until_complete(batch())
        assert not asyncio.all_tasks(loop)
    finally:
        loop.close()
    for row in result:
        if not row.quote_full:
            assert all(getattr(row,key) is None for key in ("entry_quote_raw","tokens_quote_raw",
                              "return_quote_raw","quote_at","exit_quote_at","quote_usdc_price"))
    assert all(b[2]-a[2]>=2100 for a,b in zip(dispatch,dispatch[1:]))
    return dict(dispatch=dispatch,elapsed_ms=round(loop.time()*1000),
                statuses=[r.quote_status for r in result],complete=sum(r.quote_full for r in result))
