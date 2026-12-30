"""Inert bytes, real staged validation, no HTTP transport, recording only integer results."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from email.utils import formatdate
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
import time
from types import SimpleNamespace


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
STAGES = {"trial03":"0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6",
          "trial04":"7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e"}


def need(ok, error):
    if not ok:
        raise AssertionError(error)


def load(stage):
    path = FIXED/"operator"/stage
    manifest = path.with_suffix(".json").read_bytes()
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and
         sys.version_info[:2]==(3,12) and sha256(manifest).hexdigest()==STAGES[stage],
         "use pinned isolated stage")
    pins = json.loads(manifest)
    files = {file.relative_to(path).as_posix() for file in path.rglob("*.py")}
    need(files == {k for k in pins if k.endswith(".py")}, "stage layout")
    for name in files:
        need(sha256((path/name).read_bytes()).hexdigest()==pins[name],name)
    need(not any(m in sys.modules for m in ("agents","live","data","core")), "fresh child required")
    sys.path.insert(0,str(path))
    fixture = HERE.parent/"actual/fixture.py"
    need(sha256(fixture.read_bytes()).hexdigest()==
         "9feaf7cf950e8f7fabd8837947ae3343eb2e2654e2608cb863240c6ae05db3d0","fixture")
    return run_path(str(HERE/"dispatcher.py")),run_path(str(fixture))["case"]


def now():
    return time.time(),time.monotonic_ns()


async def exercise(api, case, mode):
    from agents.proof import quote_problem, recent_sale
    from agents.risk import rug_issues
    from agents.trade import make_plan
    from data import route_preview
    from data.entry_quotes import clear_quote, capture_split
    from data.market_checks import QUOTE, _request, Unavailable
    from data.reference_deadline import capture_deadline, deadline_at
    from data.reference_rate import reference_usdc
    from data.select_preview import reference_options, disconnected
    from data.recheck import bind_pair, recheck
    from live.tokens import USDC

    at,tick = now()
    v = case(600000,now=at,tick_ns=tick)
    c,plan,proof,book = (v[k] for k in ("candidate","plan","proof","book"))
    review = []
    def safe():
        return (disconnected(book,"live",True) and book["reference_only"] is True
                and not rug_issues(c,time.time()) and recent_sale(c,time.time())
                and make_plan(c,book)==plan and v["authority"] is False and v["synthetic"] is True)
    kwargs = reference_options(book,c,plan.amount,mode="live",watching=True,disarmed=safe,
                  cycle=v["cycle"],proof=proof,clock=now,reference_usdc=reference_usdc,
                  eligible=route_preview.eligible,priced=route_preview.priced,on_selected=review.append)
    start_wall,start_tick = now()
    bound = capture_deadline(c,proof,now=start_wall,tick_ns=start_tick)
    need(kwargs and len(review)==1 and bound is not None,"selection")
    calls, evidence, stamps = [],[],[]

    class Memory:
        params, headers, cookies, auth, follow_redirects = {},{}, {},None,False
        def build_request(self,method,url):
            need(method=="GET" and url in (QUOTE,route_preview.BUILD),"local preflight")
            return SimpleNamespace(method=method,url=url,headers={"host":"api.jup.ag"})

        @asynccontextmanager
        async def stream(self,verb,url,*,params,headers,auth,timeout,follow_redirects):
            need(verb=="GET" and str(url)==QUOTE and timeout==4 and follow_redirects is False
                 and auth is None and headers=={"Cache-Control":"no-cache","Accept-Encoding":"identity"},
                 "wire")
            sell = bool(calls)
            raw = evidence[-1][2] if sell else 600000
            src,dst = (c.mint,USDC) if sell else (USDC,c.mint)
            need(len(calls)<2 and params==api["_order_params"](c,src,dst,raw)
                 and params["slippageBps"]=="74" and "taker" not in params,"unexpected dispatch")
            need(safe() and kwargs["reference_guard"](c,kwargs["usdc"]),"send scope")
            w,n = time.time_ns(),time.monotonic_ns()
            need(bound.wall<=Fraction(w,10**9)<=bound.wall+bound.budget and
                 bound.tick<=n<=bound.tick+bound.budget*10**9,"send expiry")
            if sell:
                deltas = (w-stamps[0][0], n-stamps[0][1])
                need(min(deltas)>=2_125_000_000 and max(deltas)<=12_000_000_000,"actual gap")
            stamps.append((w,n))
            calls.append(int(params["amount"]))
            side = "exit" if sell else "entry"
            bps = 75 if mode==side+"_75" else 74
            reported = raw + int(mode==side+"_wrong")
            out = reported - int(mode=="floors" and not sell)
            minimum = (out*(10000-bps)+(0 if mode=="floors" else 9999))//10000
            step = dict(label="Pump.fun Amm",ammKey=c.pair,inputMint=src,outputMint=dst,
                        inAmount=str(reported),outAmount=str(out))
            body = dict(router="metis",swapMode="ExactIn",slippageBps=bps,
                        inputMint=src,outputMint=dst,inAmount=str(reported),outAmount=str(out),
                        otherAmountThreshold=str(minimum),priceImpactPct="0.001",
                        routePlan=[dict(swapInfo=step,bps=10000)])
            if mode==side+"_split":
                body["routePlan"][0]["candidateSwaps"]=[{}, {}, {}]
            payload = json.dumps(body,allow_nan=False).encode()
            async def chunks(size):
                if not sell:
                    # Age a real clock under the original staged 4.5s and 8s limits.
                    await asyncio.sleep(2.20)
                for i in range(0,len(payload),size):
                    yield payload[i:i+size]
            h = {"date":formatdate(usegmt=True),"age":"9" if mode==side+"_stale" else "0",
                 "content-length":str(len(payload))}
            yield SimpleNamespace(headers=h,status_code=200,aiter_bytes=chunks)

    tape = Memory()
    async def receive(client,verb,url,*,params,ttl,auth):
        need(client is tape and url==QUOTE and verb=="GET" and auth is None and ttl==8,"injected call")
        data = await _request(client,verb,url,params=params,auth=auth,ttl=ttl)
        evidence.append([int(data[k]) for k in ("inAmount","outAmount","otherAmountThreshold","slippageBps")])
        return data

    target = replace(plan,amount=float(mode[5:])) if mode.startswith("size_") else plan
    method = "Build" if mode=="build" else "Order"
    with capture_split() as reasons:
        q = await api["dispatch"](tape,c,target,method=method,usdc=kwargs["usdc"],
                                  reference_guard=kwargs["reference_guard"],request=receive)
    need(len(calls)<=2,"retry")
    if mode in ("ceilings","floors"):
        need(q.quote_full and len(evidence)==len(calls)==2 and not reasons,"receipt pair")
        need(calls==[600000,evidence[0][2]] and evidence[1][0]==calls[1]==q.tokens_quote_raw
             and evidence[1][2]==q.return_quote_raw and q.entry_quote_raw==600000
             and all(r[3]==74 for r in evidence),"lot")
        check = bind_pair(review[0],q)
        w,n = now()
        def reviewed(token,stamp,monotonic):
            return recheck(token,plan,check,stamp,monotonic,clear_quote=clear_quote,quote_problem=quote_problem)
        need(reviewed(q,w,n)==q and deadline_at(bound,q,now=w,tick_ns=n)>w,"independent review")
        need(not reviewed(replace(q,return_quote_raw=q.return_quote_raw+1),w,n).quote_full,
             "substituted proceeds")
        need(not reviewed(q,w+31,n+31_000_000_000).quote_full and
             deadline_at(bound,q,now=w+31,tick_ns=n+31_000_000_000)<w+31,"expired publication")
    else:
        count = 0 if mode=="build" or mode.startswith("size_") else 2 if mode.startswith("exit_") else 1
        need(len(calls)==count and not q.quote_full and q==clear_quote(q,q.quote_status),
             (mode,q.quote_status,len(calls)))
        if mode.endswith("_75"):
            need("slippage" in q.quote_status and evidence[-1][-1]==75,"wrong bps")
        if mode.endswith("_split"):
            need(reasons==[mode.split("_")[0]+"_candidate_alternatives3"],"lost split attribution")
    return dict(inputs=calls,receipts=evidence,reason=q.quote_status,split=reasons)


async def check(stage):
    denied = []
    def audit(event,args):
        if event.startswith(("socket.","subprocess.")) or event=="os.system":
            denied.append(event)
            raise PermissionError("offline fixture only")
    sys.addaudithook(audit)
    api,case = load(stage)
    modes = ["ceilings","floors","build","size_0.4","size_0.5","size_0.599999","size_0.600001",
             "size_0.75","size_0.8","size_1.0"]
    modes += [s+"_"+f for s in ("entry","exit") for f in ("75","wrong","stale","split")]
    results = await asyncio.gather(*(exercise(api,case,m) for m in modes))
    need(not denied,"external operation")
    return dict(zip(modes,results,strict=True))


if __name__=="__main__":
    print(json.dumps(asyncio.run(check(sys.argv[1])),sort_keys=True))
