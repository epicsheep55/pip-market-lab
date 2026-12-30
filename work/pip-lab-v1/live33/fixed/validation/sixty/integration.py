"""Test in-memory wiring at the original preflight and transport call sites."""
import ast
from collections import Counter
from dataclasses import replace
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as Box

HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
EIGHT=run_path(str(HERE.parent/"eight/integrated.py"))
ADAPT=run_path(str(HERE/"adapter.py"))["bind"]
PAIR=run_path(str(FIX/"dataset/field/collector.py"))["Pair"]
N=10**9


def fixture(case):
    clock=EIGHT["FIXTURE"]["Clock"]()
    clock.ns=4*N
    ns=lambda:(10_000*N+clock.ns,clock.ns)
    recorded=lambda s:(10_000_000_000+round(s*10**6),round(s*N))
    clocks=lambda:(ns()[0]//1000,clock.ns)
    env,_=EIGHT["isolated"](clock)
    client=EIGHT["FIXTURE"]["Client"]()
    client.cookies={}
    client.follow_redirects=False
    backend=[]
    async def inert(req):
        backend.append(clocks())
        return Box(status_code=204,headers={})
    scope=Box(base=recorded(0),stage=clocks(),position=1,phase="pricing",suspended=set(),open=lambda:True,
              allow=lambda kind,req:kind,visited=set(),start_us=recorded(0)[0],until_us=recorded(900)[0],
              clock_limit=30*N,last=recorded(.25),last_leg=None,requests=[],sends=Counter(),states=Counter(),
              rejects=Counter(),counters=Counter(),tally=Counter(),send_tries=0,
              backend=Box(handle_async_request=inert))
    def local_preflight(*args):
        env["_preflight"](*args)
        if case.startswith("pre_"):
            clock.ns+=150_000_000
    env.update(JUP="inert",METHODS="A",wall=lambda:(clock.time(),clock.ns),clocks=clocks,
               httpx=Box(RequestError=ValueError,HTTPError=RuntimeError),
               deferred_quotes=lambda *args:False,preview=env["route_preview"],
               route=Box(_preflight=local_preflight,_order_params=env["_order_params"]),
               reference_usdc=EIGHT["RATE"]["reference_usdc"],
               disconnected=EIGHT["SELECT"]["disconnected"],
               reference_options=EIGHT["SELECT"]["reference_options"],
               capture_deadline=EIGHT["BOUND"]["capture_deadline"])
    release=ast.parse((FIX/"operator/study/release.py").read_bytes())
    def node(name,body=release.body):
        return next(x for x in body if getattr(x,"name",None)==name)
    attempt=node("Attempt")
    attempt.body=[node(name,attempt.body) for name in ("__init__","guard","valid","safe","prepare","start")]
    # The book used for the arithmetic changes. The disconnected transport stays untouched.
    valid=node("valid",attempt.body)
    plan,=[x for x in ast.walk(valid) if isinstance(x,ast.Call) and ast.unparse(x.func)=="make_plan"]
    assert ast.unparse(plan)=="make_plan(self.c, REFERENCE)"
    plan.args[1]=ast.Name("EIGHT",ast.Load())
    start=node("start",attempt.body)
    insert=ast.parse("""
t=self.wire.step(kind,self.c,self.proof,t,previous=self.f.last)
need(t is not None and self.f.start_us<=t[0]<self.f.until_us)
""").body
    start.body[1:1]=insert
    start.body.append(ast.Return(value=ast.Name("t",ast.Load())))
    transmit=node("transmit",node("Fence").body)
    call,=[x for x in ast.walk(transmit) if isinstance(x,ast.Expr)
           and ast.unparse(x)=="self.active.start(kind, t)"]
    branch,=[x for x in ast.walk(transmit) if isinstance(x,ast.If) and call in x.body]
    branch.body[branch.body.index(call)]=ast.Assign(targets=[ast.Name("t",ast.Store())],value=call.value)
    module=ast.Module([attempt,node("amount"),transmit],[])
    exec(compile(ast.fix_missing_locations(module),"<proposed offline insertion>","exec"),env)
    c=env["Candidate"]("C","LAB",1.,10000.,pair="pool",dex_id="pumpswap",quote_mint="U",
        migration_verified=True,migration_mint="C",migration_pool="pool",migration_at=10000.65,
        migration_source="Solana finalized · PumpSwap",contract_safe=True,token_program="legacy",
        mint_decimals=6,mint_check="verified",creator="reported",mint_disabled=True,
        freeze_disabled=True,largest_pct=3.,top10_pct=22.,lp_locked_pct=100.,
        liquidity_usd=50_000.,age_minutes=20.,sale_at=10000.8,flow_at=10000.9,seller_wallets=1,
        btc_change_pct=0.,sol_change_pct=0.,volatility_pct=4.,audit_at=10000.1,
        macro_at=10000.85,dev_status="history not requested")
    if case=="pre_sale":
        c=replace(c,sale_at=10004.-120+.05)
    if case=="send_stale":
        c=replace(c,sale_at=10005.-120+.05)
    if case=="reverse_stale":
        c=replace(c,sale_at=10007.25-120+.05)
    if case=="prior_warning":
        c=replace(c,dev_status="issuer sale")
    h=EIGHT["RATE"]["Stamp"](10000.5,500_000_000,0,0.)
    proof=EIGHT["RATE"]["capture"](c,cycle=1,slot=100,block=102,raw_usdc=1,
        price_clock=replace(h,date_age=56.45 if case=="pre_rate" else 0.),
        mint_clock=replace(h,date_age=26.45 if case=="pre_mint" else 0.))
    native=env["make_plan"](c,env["EIGHT"])
    item=env["Attempt"](client,scope,1,c,native,proof,recorded(.75))
    assert item.raw==600_000
    if not item.prepare():
        return dict(prepared=False,handoffs=len(backend))
    def clear(token):
        if case in ("send_stale","queued","cutoff") and item.issued==0:
            clock.ns+=150_000_000
        if case=="reverse_stale" and item.issued==1 and item.expect:
            clock.ns+=150_000_000
        return token is c and item.guard()
    checks=Box(market=env["market"],warning=env["warning"],eligible=env["eligible"],
        priced=env["priced"],reference_usdc=env["reference_usdc"],clear=clear,clock=ns)
    wire=item.wire=ADAPT(EIGHT["GUARD"]["bind"],c,proof,cycle=1,base=scope.base,
        anchor=item.anchor,stage=scope.stage,rate=item.options["usdc"],checks=checks)
    assert wire.ready
    item.pair=PAIR("order",item.raw,*scope.stage)
    scope.active=item
    if case=="cutoff":
        scope.until_us=recorded(5.10)[0]
    if case=="price_gap":
        scope.last=recorded(2.89)
    for step,stamp in (("entry",5.),("sale",7.25 if case!="queued" else 7.40)):
        clock.ns=round(stamp*N)
        item.expect=(step,)
        assert item.safe()
        try:
            EIGHT["drive"](env["transmit"](scope,Box(url=Box(host="inert")),step))
        except ValueError:
            wire.hold()
            return dict(prepared=True,handoffs=len(backend),held=step,complete=wire.complete)
        item.expect=None
        assert backend[-1]==scope.last==scope.last_leg==item.pair.last_dispatch
        assert scope.last==(scope.requests[-1]["us"],scope.requests[-1]["ns"])
        clock.ns+=100_000_000
        receipt=clocks()
        item.pair.receive(step,600_000,604_473,600_000,*receipt)
        assert wire.step(step+"_done",c,proof,receipt)
    clock.ns+=10_000_000
    finish=wire.step("finish",c,proof,clocks())
    scope.phase="review"
    for step in ("review","publish"):
        clock.ns+=35_000_000
        assert wire.step(step,c,proof,clocks()) and not wire.complete
        clock.ns+=15_000_000
        assert wire.through(step,ns())
    checked=item.pair.finish(*finish,True,wire.complete)
    assert checked["checks_ok"] and checked["fresh_now"] and wire.complete
    return dict(prepared=True,handoffs=len(backend),offset_ns=[x[1] for x in backend],
                complete=wire.complete)


def shared(when,delay):
    """Two separate slots, one serial handoff sequence and one shared cohort clock."""
    origin=10_000
    now=0
    def exact():
        return (origin*N+now,now)
    def stamp(t):
        return ((origin*N+t)//1000,t)
    def clear(c):
        nonlocal now
        if c is rows[1][1] and now==target:
            now+=delay
        return True
    target=(13 if when=="review" else 14)*N
    h=Box(wall=origin+1.,tick_ns=N,date_age=0,age=0)
    checks=Box(clock=exact,market=lambda *_:True,warning=lambda _:False,eligible=lambda *_:True,
               priced=lambda *_:True,reference_usdc=lambda *_,**kw:1.,clear=clear)
    rows=[]
    for i in (0,1):
        c=Box(creator="issuer",mint=f"asset{i}",pair=f"pool{i}",quote_mint="stable",
              migration_source="Solana finalized · PumpSwap",observed_at=origin+.25,
              migration_at=origin+1.5,audit_at=origin+.75,macro_at=origin+2.5,
              flow_at=origin+2.5,sale_at=origin-120+target/N+.125 if not i else origin+2.25)
        p=Box(mint_clock=h,price_clock=h,cycle=1)
        w=ADAPT(EIGHT["GUARD"]["bind"],c,p,cycle=1,base=stamp(0),anchor=stamp(2*N),
                stage=stamp(3*N),rate=1.,checks=checks)
        rows.append((w,c,p))
    previous=stamp(N//2)
    for (w,c,p),start in zip(rows,(4*N,9*N),strict=True):
        for name,delta in (("entry",0),("entry_done",100),("sale",2250),("sale_done",2300),
                           ("finish",2350)):
            now=start+delta*10**6
            send=name in ("entry","sale")
            result=w.step(name,c,p,stamp(now),previous=previous if send else None)
            assert result
            if send:
                previous=result
    active=rows
    outcomes={}
    pub=13*N+delay+1_000_000 if when=="review" else 14*N
    for name,now in (("review",13*N),("publish",pub)):
        for w,c,p in active:
            assert w.step(name,c,p,stamp(now)) and not w.complete
        common=exact()
        active=[r for r in active if r[0].through(name,common)]
        outcomes[name]=[r[0].ready for r in rows]
    outcomes["complete"]=[r[0].complete for r in rows]
    assert outcomes["complete"]==[delay<125_000_000,True]
    if when=="publish":
        assert outcomes["review"]==[True,True]
    return outcomes


def verify():
    results={}
    for case in ("control","queued","pre_mint","pre_rate","pre_sale","prior_warning",
                 "send_stale","reverse_stale","cutoff","price_gap"):
        result=results[case]=fixture(case)
        if case.startswith("pre_"):
            assert result==dict(prepared=False,handoffs=0)
        elif case in ("control","queued"):
            assert result["complete"] and result["handoffs"]==2
            assert result["offset_ns"][0]==(5*N if case=="control" else 5_150_000_000)
        else:
            assert result["prepared"] and not result["complete"]
            assert result["handoffs"]==int(case=="reverse_stale")
    return dict(preflight_and_send=results,batch={
        stage:{str(delay):shared(stage,delay) for delay in (120_000_000,250_000_000)}
        for stage in ("review","publish")})


if __name__=="__main__":
    print(verify())
