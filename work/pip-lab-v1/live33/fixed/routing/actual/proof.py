"""A local stream of synthetic bytes. There is deliberately no HTTP client or socket transport."""
import ast
import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal
from email.utils import formatdate
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
import time
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
TRIAL = FIXED / "operator/trial03"
DISPATCH = HERE.parent / "control/dispatcher.py"
HELPER = HERE.parent / "native/barriers/build.py"
RELEASE = FIXED / "operator/study/release.py"


def need(ok, why):
    if not ok:
        raise AssertionError(why)


def pinned(path, expected):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == expected, path.name)
    return raw


def scope():
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
         and __debug__ and not any(k in sys.modules for k in ("live","data","agents","core")),
         "requires fresh isolated Python 3.12 -B -I")
    manifest = json.loads(pinned(TRIAL.with_suffix(".json"),
                    "0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6"))
    files = {p.relative_to(TRIAL).as_posix() for p in TRIAL.rglob("*.py")}
    need(files == {p for p in manifest if p.endswith(".py")}, "unexpected code")
    for name in files:
        pinned(TRIAL/name, manifest[name])
    pin = "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9"
    pinned(DISPATCH, pin)
    pinned(HELPER, "abf6baecbb87dbbe698bfae8e4582392dc7f4673d913c080bab14c8c77ee81a7")
    release = ast.parse(pinned(RELEASE,
        "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"))
    profile = {}
    for node in release.body:
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in ("REFERENCE", "EIGHT"):
            profile.update({k.arg:ast.literal_eval(k.value) for k in node.value.keywords})
    need(profile["equity"] == profile["capital"] == 8. and profile["cash"] == 7.40
         and profile["reference_only"] is True and profile["risk_mode"] == "balance_no_pause",
         "unexpected EIGHT assumptions")
    return profile


def setup():
    profile = scope()
    # These are the sealed definitions in the disposable child process only.
    sys.path.insert(0, str(TRIAL))
    from core.models import Candidate
    from agents.trade import make_plan
    from data import entry_quotes, route_preview
    from data.market_checks import QUOTE, _request
    from live.tokens import USDC, TOKEN_PROGRAM
    api = run_path(str(DISPATCH))
    need(entry_quotes._request is _request and entry_quotes._SLIP == 74 and route_preview.SLIP == 75,
         "unequal reader")
    h = run_path(str(HELPER))["_components"]()[0]
    build = h["direct"].direct_build
    def fixture(units):
        depth = {400000:49000.,600000:51000.,800000:110000.}[units]
        t = time.time()-1
        c = Candidate(h["mint"], "LAB", 1., t, source="live", pair=h["pool"],
              quote_mint=USDC, dex_id="pumpswap", token_program=TOKEN_PROGRAM,
              mint_decimals=6, mint_check="verified", contract_safe=True, migration_verified=True,
              migration_at=t, migration_mint=h["mint"], migration_pool=h["pool"],
              migration_source="Solana finalized · PumpSwap", audit_at=t, macro_at=t,
              liquidity_usd=depth, whale_wallets=3 if units==800000 else None,
              mint_disabled=True, freeze_disabled=True, age_minutes=20., top10_pct=30.,
              largest_pct=5., lp_locked_pct=100., dev_rugs=0, dev_dumps=0,
              btc_change_pct=0., sol_change_pct=0., volatility_pct=1.,
              creator="fixture", seller_wallets=1, flow_at=t, sale_at=t)
        return c, profile.copy()

    class Memory:
        """Only two ordered reads exist. No request, callback or network fallback."""
        def __init__(self, c, method, raw, fault):
            self.c, self.method, self.next, self.fault = c, method, raw, fault
            self.endpoint = QUOTE if method == "Order" else route_preview.BUILD
            self.params, self.headers, self.auth = {}, {}, None
            self.inputs, self.templates, self.point, self.origin = [], [], None, None

        def build_request(self, verb, url):
            need(verb == "GET" and url in (QUOTE, route_preview.BUILD), "preflight")
            return SimpleNamespace(headers=self.headers)

        @asynccontextmanager
        async def stream(self, verb, url, *, params, auth, headers, follow_redirects, timeout):
            need(verb == "GET" and str(url) == self.endpoint and len(self.inputs) < 2
                 and auth is None and follow_redirects is False and timeout == 4
                 and headers == {"Cache-Control":"no-cache","Accept-Encoding":"identity"}, "stream")
            sell = len(self.inputs) == 1
            c, units = self.c, self.next
            src, dst = (c.mint,USDC) if sell else (USDC,c.mint)
            if self.method == "Order":
                expected = api["_order_params"](c, src, dst, units)
            else:
                if not sell:
                    self.point = params["taker"]
                expected = route_preview.params(self.point, src, dst, units)
            need(params == expected, "unexpected method, asset, units or retry")
            at = time.time_ns(),time.monotonic_ns()
            if not sell:
                self.origin = at
            else:
                elapsed = [n-a for n,a in zip(at,self.origin,strict=True)]
                need(min(elapsed) >= 2_125_000_000 and max(elapsed) <= 12_000_000_000,
                     "receipt fixture pacing")
            self.inputs.append(int(params["amount"]))
            side = "reverse" if sell else "entry"
            raw = units + int(self.fault == side+"_amount")
            if self.method == "Order":
                bps = 75 if self.fault in ("reported_75", side+"_75") else 74
                info = dict(label="Pump.fun Amm", ammKey=c.pair, inputMint=src, outputMint=dst,
                            inAmount=str(raw), outAmount=str(raw))
                data = dict(router="metis", swapMode="ExactIn", inputMint=src, outputMint=dst,
                            inAmount=str(raw), outAmount=str(raw), slippageBps=bps,
                            otherAmountThreshold=str((raw*(10000-bps)+9999)//10000),
                            priceImpactPct="0.001", routePlan=[dict(swapInfo=info,bps=10000)])
            else:
                data = build(sell,raw,raw,self.point,c.token_program,c.pair)
            if self.fault == side+"_impact":
                data["priceImpactPct"] = "0.0101"
            self.next = int(data["otherAmountThreshold"])
            self.templates.append(dict(input=int(data["inAmount"]), nominal=int(data["outAmount"]),
                                  minimum=self.next, bps=data["slippageBps"]))
            payload = json.dumps(data, allow_nan=False).encode()
            async def chunks(n):
                # Make the fake first body arrive after the spacing boundary.
                # Real time, reader lock, cooldown, timeouts and TTL remain intact.
                if not sell:
                    await asyncio.sleep(2.20)
                for i in range(0,len(payload),n):
                    yield payload[i:i+n]
            hd = {"age":"9" if self.fault=="stale_"+side else "0", "date":formatdate(usegmt=True),
                  "content-length":str(len(payload))}
            yield SimpleNamespace(status_code=200, headers=hd, aiter_bytes=chunks)

    async def floor(method):
        c, book = fixture(400000)
        tape = Memory(c,method,400000,"none")
        calls = []
        def deny(*args):
            calls.append(False)
            return False
        q = await api["dispatch"](tape,c,make_plan(c,book),method=method,usdc=1.,
                                  reference_guard=deny,request=_request)
        need(not q.quote_full and not calls and not tape.inputs
             and q.quote_status == "entry invalid screening amount", "dispatcher size gate")
        return q.quote_status

    adapter = run_path(str(HERE/"adapter.py"))
    return adapter["_bind"](fixture, Memory, api["dispatch"]), floor


async def checks():
    denied = []
    def audit(event, args):
        if event.startswith(("socket.", "subprocess.")) or event == "os.system":
            denied.append(event)
            raise PermissionError("offline receipts only")
    sys.addaudithook(audit)
    replay, floor = setup()
    tests = [(n,lane,"none") for n in (400000,600000,800000)
             for lane in ("ordinary","guarded_order","guarded_build","study_order","study_build")]
    tests += [(n,lane,fault) for n,lane in ((400000,"ordinary"),(600000,"ordinary"),
              (600000,"study_order"),(600000,"study_build"),(600000,"guarded_build"))
              for fault in ("entry_amount","reverse_amount","stale_entry","stale_reverse",
                            "entry_impact","reverse_impact","wrong_cycle")]
    tests += [(n,lane,f) for n,lane in ((400000,"ordinary"),(600000,"ordinary"),(600000,"study_order"))
              for f in ("reported_75","entry_75","reverse_75")]
    results = await asyncio.gather(*(replay(n,lane=lane,fault=f) for n,lane,f in tests))
    matrix = {f"{n}_{lane}_{f}":out for (n,lane,f),out in zip(tests,results,strict=True)}
    refusals = {m: await floor(m) for m in ("Order","Build")}
    for n in (True,400000.,400001,399999,500000,599999,600001,0,1,"400000",None):
        r = await replay(n)
        need(r["reason"] == "size" and r["inputs"] == [],"size substitution")
    independent = run_path(str(HERE/"critic/check.py"))["check"]()
    need(not denied,"external operation attempted")
    return dict(cases=matrix, dispatcher_floor=refusals, invalid_sizes=11, external_calls=len(denied),
                independent=independent)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(checks()),sort_keys=True))
