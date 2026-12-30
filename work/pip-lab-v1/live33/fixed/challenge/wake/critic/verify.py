"""Lift only the local call chain. No application imports, sockets or real timers."""
import ast
import builtins
from contextlib import nullcontext
from decimal import Decimal
from email.utils import formatdate, parsedate_to_datetime
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as NS

OP = Path(__file__).resolve().parents[3] / "operator"
PINS = {3: "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107",
        4: "52456de567be627adaf8942f4c05c880bbacb1c9665d7ce2e88b8a6a6e9c148f"}
NOW = 1_700_000_000


def lift(version):
    trial = OP / f"trial0{version}"
    def take(path, pin, names):
        src = (trial / path).read_bytes()
        assert sha256(src).hexdigest().startswith(pin)
        nodes = [n for n in ast.walk(ast.parse(src)) if type(n) in
                 (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef) and n.name in names]
        assert len(nodes) == len(names)
        return nodes
    nodes = take("data/entry_quotes.py", PINS[version],
                 {"_BridgeMismatch", "_raw", "_reference_check", "_leg", "clear_quote", "enrich_quotes"})
    nodes += take("data/market_checks.py","3112a83f42c7d31e",{"_request","_unique"})
    nodes += take("data/select_preview.py","355f917fdd44b66b",
                  {"_number","_reference","disconnected","preview_rate","reference_options"})
    nodes += take("core/pipeline.py","ee62dfeae4c93f65",{"_routes"})
    return compile(ast.Module(body=nodes,type_ignores=[]), "synthetic-quote-chain", "exec")


class Refusal(Exception):
    pass


def scenario(code, mode="guarded", issue="", side=1, status=200, early=False):
    waits, sent, proof, guards, cool, attempts = [], [], [], [], {}, []
    pace = NS(lock=nullcontext(), due=0., next_alternate=0., reference_until=0.)
    state = NS(t=0., good=True)
    token = NS(source="live", mint="test", pair="pool", dex_id="pumpswap", quote_mint="bridge",
               token_program="program", migration_source="Solana finalized · PumpSwap",
               migration_verified=True, contract_safe=True, price=.01, mint_decimals=6,
               observed_at=NOW-2, migration_at=NOW-2, quote_full=True, quote_status="old",
               quote_at=1, exit_quote_at=2, entry_quote_raw=7, tokens_quote_raw=8,
               return_quote_raw=9, impact_pct=.01, quote_pool="old", quote_mint_in_scope="old",
               quote_usdc_price=1.)
    book = dict(mode="live", execution="real", connected=False, authorized=False, armed=False,
                funded=False, reference_only=True, positions=[], stale=[], halt_until=0, pending=False,
                protective_stops_active=False, usdc_price=1.)
    if mode == "active":
        book.update(connected=True,authorized=True,armed=True,funded=True,reference_only=False)

    async def sleep(delay):
        waits.append(round(delay*1e6))
        advance = delay - ([.006,.002,0][len(waits)-1] if early else 0)
        state.t += max(0,advance)
        if issue == "cool_wait":
            cool[client] = {"api.jup.ag":20.}

    def current(*a, **kw):
        proof.append(round(state.t*1e6))
        if issue == "cool_proof" and len(proof) == 3:
            cool[client] = {"api.jup.ag":20.}
        if issue == "final" and len(proof) == 7:
            return None
        return 1. if state.good else None

    def route(*_):
        if issue == "bridge" and len(sent) >= side:
            raise env["_BridgeMismatch"]("unsupported SOL bridge", clmm_detour=True)

    def measure(*a, **kw):
        if issue == "proof" and len(sent) == side:
            state.good = False
        if issue == "expired" and len(sent) == side:
            state.t = 20.
        return 9926, .1

    class Client:
        headers, params, auth = {}, {}, None
        def build_request(self,*_):
            return NS(headers={})
        def stream(self, method, parsed, **options):
            assert method=="GET" and options["auth"] is None and options["follow_redirects"] is False
            params = options["params"]
            sent.append((parsed.kind, params["amount"], round(state.t*1e6)))
            data = dict(inputMint=params["inputMint"],outputMint=params["outputMint"],
                        inAmount=params["amount"],outAmount="10000",otherAmountThreshold="9926",
                        swapMode="ExactIn",router="metis",slippageBps=74)
            async def chunks(_):
                yield json.dumps(data).encode("ascii")
            return nullcontext(NS(status_code=status if len(sent)==side else 200,
                                  headers={"date":formatdate(NOW+state.t,usegmt=True),"retry-after":"12"},
                                  aiter_bytes=chunks))

    def fake_import(name,*args):
        assert name=="live.tokens"
        return NS(USDC="base")

    client=Client()
    env = dict(__builtins__={**vars(builtins),"__import__":fake_import},
               Candidate=NS, Plan=NS, _Pace=lambda:pace, _PACING={client:pace}, _COOL=cool,
               USDC="base", WSOL="bridge", TOKEN_PROGRAM="program", TOKEN_2022="other",
               MAX_ENTRY=1, MAX_SLIPPAGE_PCT=1., _SLIP=74, _EXCLUDE="test", _GAP=2.1,
               _LEG_SECONDS=4.5, _BATCH_SECONDS=20., _LIMIT=196608, QUOTE="order",
               Unavailable=Refusal, Fraction=Fraction, Decimal=Decimal, json=json,
               parsedate_to_datetime=parsedate_to_datetime, _impact=lambda *_:.1, _route=route,
               _response_clock=lambda:round(state.t*1e9), mint_address=lambda *_:True,
               replace=lambda c,**changes:NS(**(vars(c)|changes)),
               asyncio=NS(sleep=sleep,timeout=lambda *_:nullcontext()),
               httpx=NS(URL=lambda name:NS(scheme="https",host="api.jup.ag",userinfo="",fragment="",kind=name),
                        HTTPError=OSError,InvalidURL=ValueError),
               time=NS(time=lambda:NOW+state.t, monotonic=lambda:state.t,
                       monotonic_ns=lambda:round(state.t*1e9),get_clock_info=lambda *_:NS(resolution=.015625)),
               route_preview=NS(eligible=lambda *_:True, priced=lambda *_:True, measure=measure,
                    BUILD="build", ImpactLimit=type("ImpactLimit",(Refusal,),{}),placeholder=lambda:"fixture",
                    params=lambda point,src,dst,raw:dict(inputMint=src, outputMint=dst, amount=str(raw))),
               reference_usdc=current,preview_market=lambda *_:True,preview_priced=lambda *_:True,
               rug_issues=lambda *_:False,recent_sale=lambda *_:True,chart_blocks_entry=lambda *_:False,
               make_plan=lambda *_:NS(amount=.50,gas_usd=.02))
    exec(code,env)
    request = env["_request"]
    async def count(*args,**kwargs):
        attempts.append(args[2])
        return await request(*args,**kwargs)
    env["_request"]=count
    ref = (4,object(),lambda:True,guards.append) if mode != "ordinary" else None
    call=env["_routes"](NS(mode="live",watching=True),client,token,book,reference=ref)
    try:
        call.send(None)
    except StopIteration as done:
        out=done.value
    else:
        raise AssertionError("unexpected external await")
    assert len(guards)==int(mode=="guarded")
    if out.quote_full is False:
        assert all(getattr(out,k) is None for k in ("quote_at","exit_quote_at","entry_quote_raw",
                   "tokens_quote_raw","return_quote_raw","impact_pct","quote_usdc_price"))
        assert out.quote_pool==out.quote_mint_in_scope==""
    else:
        assert out.quote_status=="verified" and out.entry_quote_raw==500000 and out.tokens_quote_raw==9926
    return dict(sent=sent, attempted=attempts, proof=proof, pauses=waits, status=out.quote_status,
                cooldown=cool.get(client,{}).get("api.jup.ag",0), due=pace.due)


def verify():
    def files(v):
        root=OP/f"trial0{v}"
        return {x.relative_to(root).as_posix():sha256(x.read_bytes()).hexdigest() for x in root.rglob("*.py")}
    old,new=files(3),files(4)
    assert new.keys()-old.keys()=={"tests/test_reference_wake.py"} and not old.keys()-new.keys()
    assert new["tests/test_reference_wake.py"].startswith("902010b702180a20")
    assert {k for k in old if old[k]!=new[k]}=={"data/entry_quotes.py"}
    def other_nodes(v):
        tree=ast.parse((OP/f"trial0{v}"/"data/entry_quotes.py").read_bytes())
        return [ast.dump(n) for n in tree.body if getattr(n,"name",None)!="_leg"]
    assert other_nodes(3)==other_nodes(4)
    first, second = lift(3), lift(4)
    assert scenario(first,early=True)["status"] == "exit reference pacing incomplete"
    repaired = scenario(second,early=True)
    assert repaired["status"]=="verified" and repaired["sent"]==[("build","500000",0),("build","9926",2115625)]
    for side in (1,2):
        for issue, reason in (("bridge","unsupported SOL bridge"),("proof","expired market evidence"),
                              ("expired","quote timed out")):
            r=scenario(second,issue=issue,side=side)
            assert r["status"]==("entry " if side==1 else "exit ")+reason, r
            assert r["attempted"]==["build"]*side and len(r["sent"])==side
        for status in (400,401,403,429,451,500):
            r=scenario(second,status=status,side=side)
            assert r["attempted"]==["build"]*side and len(r["sent"])==side and r["status"]!="verified"
            assert bool(r["cooldown"]) == (status in (401,403,429,451))
    final=scenario(second,issue="final")
    assert len(final["proof"])==7 and final["status"]=="exit expired market evidence"
    for issue in ("cool_wait","cool_proof"):
        a,b=[scenario(c,issue=issue) for c in (first,second)]
        assert a["sent"]==b["sent"] and a["status"]==b["status"] and b["status"].endswith("on cooldown")
        assert len(a["attempted"])==len(b["attempted"])+1 and b["due"]<a["due"]
    comparisons=0
    for mode in ("ordinary","active"):
        for args in ({},{"issue":"bridge"},{"status":429},{"early":True}):
            a,b=[scenario(c,mode=mode,**args) for c in (first,second)]
            assert a==b and not a["proof"]
            if args.get("issue")=="bridge":
                assert a["attempted"]==(["order","order"] if mode=="ordinary" else ["build"])
            comparisons+=1
    return dict(unchanged_python_files=len(old)-1, unguarded_comparisons=comparisons,
                provider_rejections=12, guarded_bridge_refusals=2,
                guarded_retries=0, late_proof_or_timeout_refusals=5, cooldown_intercepts=2,
                repaired_exit_us=repaired["sent"][1][2], external_requests=0)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
