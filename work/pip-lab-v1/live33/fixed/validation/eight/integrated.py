"""Native 600k timing control using isolated staged reader and dispatcher functions."""
import ast
from dataclasses import replace
from decimal import ROUND_DOWN, ROUND_CEILING
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as Box


HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
TRIAL=FIX/"operator/trial03"
RELEASE=FIX/"operator/study/release.py"
CLOCK=10**9
def fixture_env():
    # Reuse only inert fixture support. Exclude the earlier study's run_path calls.
    path=FIX/"routing/control/prices.py"
    tree=ast.parse(path.read_bytes())
    names={"need","bodies","Clock","Client","decode","env_for"}
    tree.body=[n for n in tree.body if isinstance(n,(ast.Import,ast.ImportFrom))
               or getattr(n,"name","") in names]
    env=dict(__name__="__main__",HERE=path.parent,TRIAL=TRIAL,NS_SEC=CLOCK)
    exec(compile(tree,str(path),"exec"),env)
    return env

FIXTURE=fixture_env()
RATE=run_path(str(TRIAL/"data/reference_rate.py"))
SELECT=run_path(str(TRIAL/"data/select_preview.py"))
REVIEW=run_path(str(TRIAL/"data/recheck.py"))
BOUND=run_path(str(TRIAL/"data/reference_deadline.py"))
GUARD=run_path(str(HERE/"guard.py"))


def isolated(clock):
    env=FIXTURE["env_for"](clock)
    env.update(ROUND_CEILING=ROUND_CEILING,ROUND_DOWN=ROUND_DOWN,Fraction=FIXTURE["Fraction"],
               limits_for=run_path(str(TRIAL/"core/limits.py"))["limits_for"])
    for file,names in (
        ("core/models.py","MAX_AGE"),
        ("agents/trade.py","make_plan plan_and_limits"),
        ("agents/proof.py","recent_sale"),
        ("agents/risk.py","MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues"),
        ("agents/strength.py","WARNINGS warning"),
        (RELEASE,"REFERENCE EIGHT market is_valid safe_age need elapsed")):
        exec(FIXTURE["bodies"](TRIAL/file,names),env)
    env["safety"]=Box(fresh=env["fresh"],number=env["number"])
    staged=env.copy()
    exec(FIXTURE["bodies"](TRIAL/"data/entry_quotes.py","_leg enrich_quotes"),staged)
    template=ast.parse(RELEASE.read_bytes())
    attempt,=[n for n in template.body if getattr(n,"name",None)=="Attempt"]
    valid,=[n for n in attempt.body if getattr(n,"name",None)=="valid"]
    exec(compile(ast.Module([valid],[]),"release eligibility","exec"),env)
    # release.REFERENCE cannot enter the connected market chart branch.
    env["chart_blocks_entry"]=lambda c,book: False
    return env,staged


def drive(coro):
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("Unexpected asynchronous wait")


def exercise(scenario, *, reader="guarded"):
    clock,client = FIXTURE["Clock"](),FIXTURE["Client"]()
    clock.ns=CLOCK
    def stamp():
        return 10_000*CLOCK + clock.ns,clock.ns
    env,native=isolated(clock)
    start=clock.time()
    c=env["Candidate"]("C","LAB",1.,10000.,pair="pool",dex_id="pumpswap",quote_mint="U",
        migration_verified=True,migration_mint="C",migration_pool="pool",migration_at=10000.65,
        migration_source="Solana finalized · PumpSwap",contract_safe=True,token_program="legacy",
        mint_decimals=6,mint_check="verified",creator="reported",mint_disabled=True,
        freeze_disabled=True,largest_pct=3.,top10_pct=22.,lp_locked_pct=100.,
        liquidity_usd=50_000.,age_minutes=20.,sale_at=10000.8,flow_at=10000.9,seller_wallets=1,
        btc_change_pct=0.,sol_change_pct=0.,volatility_pct=4.,audit_at=10000.1,
        macro_at=10000.85,dev_status="history not requested")
    if scenario in ("stale_entry","inside_callback"):
        c=replace(c,sale_at=start-119.9)
    if scenario=="stale_sale":
        c=replace(c,sale_at=start-120+2.110)
    if scenario=="stale_review":
        c=replace(c,sale_at=start-120+2.250)
    if scenario=="stale_publish":
        c=replace(c,macro_at=start-600+2.280)
    if scenario=="issuer":
        c=replace(c,dev_status="issuer sale")
    if scenario=="low":
        c=replace(c,liquidity_usd=30000.)
    plan=env["make_plan"](c,env["EIGHT"])
    release_plan=env["make_plan"](c,env["REFERENCE"])
    assert (plan.amount, release_plan.amount)==((.4,.5) if scenario=="low" else (.6,.75))
    h=RATE["Stamp"](10000.5,500_000_000,0,0.)
    proof=RATE["capture"](c,cycle=1,slot=100,block=102,raw_usdc=1,
        price_clock=replace(h,date_age=59.45 if scenario=="late_rate" else 0.),
        mint_clock=replace(h,date_age=29.45 if scenario=="late_mint" else 0.))
    handles=[]
    opts=SELECT["reference_options"](env["EIGHT"],c,plan.amount,mode="live",watching=True,
        disarmed=lambda:True,cycle=1,proof=proof,clock=lambda:(clock.time(),clock.ns),
        reference_usdc=RATE["reference_usdc"],eligible=env["eligible"],priced=env["priced"],
        on_selected=handles.append)
    if scenario=="low":
        assert opts is None
        return dict(native=400000,release=500000,selected=False)
    assert opts and len(handles)==1 and opts["usdc"]==1.
    baseline=BOUND["capture_deadline"](c,proof,now=start,tick_ns=clock.ns)
    assert baseline is not None
    # A $0.60 plan with valid evidence cannot be substituted into the prior $10 profile.
    item=Box(f=Box(base=(10_000_000_000,0)),bound=baseline,c=c,
             anchor=(10_000_750_000,750_000_000),plan=plan)
    assert env["valid"](item,(10_001_000_000,CLOCK)) is False
    item.plan=release_plan
    assert env["valid"](item,(10_001_000_000,CLOCK)) is True
    def clear(candidate):
        if scenario=="inside_callback":
            clock.ns+=150_000_000
        return candidate is c
    checks=Box(market=env["market"],warning=env["warning"],eligible=env["eligible"],
        priced=env["priced"],reference_usdc=RATE["reference_usdc"],clear=clear,clock=stamp)
    check=GUARD["bind"](c,proof,cycle=1,base=(10_000*CLOCK,0),
        anchor=(10_000*CLOCK+750_000_000,750_000_000),stage=stamp(),rate=1.,checks=checks)
    calls,blocked,release_valid=[],[],{}
    def permit(step):
        wall,tick=stamp()
        release_valid[step]=env["valid"](item,(wall//1000,tick))
        if reader=="guarded" and not check(step,c,proof,stamp()):
            blocked.append(step)
            return False
        if reader=="guarded" and step in ("review","publish"):
            assert check.through(step,stamp())
        return True
    async def request(who,verb,target,*,params,auth,ttl):
        assert who is client and verb=="GET" and target=="order" and auth is None and ttl==8
        assert params["slippageBps"]=="74"
        src,dst=params["inputMint"],params["outputMint"]
        step="entry" if src=="U" else "sale"
        if step=="entry" and (scenario in ("queued","stale_entry","late_mint","late_rate")
                              or (scenario=="inside_callback" and reader=="dispatcher")):
            clock.ns+=150_000_000
        if step=="sale":
            # The older study's stricter spacing is enforced at the actual handoff.
            clock.ns=max(clock.ns,calls[0][1]+2_125_000_000)
        if not permit(step):
            raise env["Unavailable"]("expired market evidence")
        if reader=="guarded":
            assert check.stamp==stamp()
        calls.append((step,clock.ns))
        raw=int(params["amount"])
        assert raw==600_000
        nominal=raw*10_000//9926
        floor=(nominal*9926+9999)//10000
        assert floor==raw
        hop=dict(bps=10000,swapInfo=dict(inputMint=src,outputMint=dst,ammKey=c.pair,
                 inAmount=str(raw),outAmount=str(nominal),label="Pump.fun Amm"))
        clock.ns+=100_000_000
        if step=="entry" and not permit("entry_done"):
            raise env["Unavailable"]("expired market evidence")
        return dict(inputMint=src,outputMint=dst,inAmount=str(raw),outAmount=str(nominal),
                    otherAmountThreshold=str(floor),slippageBps=74,routePlan=[hop],
                    priceImpactPct="0.001",swapMode="ExactIn",router="metis")
    if reader.startswith("native"):
        native["_request"]=request
        selected=opts["reference_guard"] if reader=="native_callback" else None
        quoted=drive(native["enrich_quotes"](client,c,plan,reference_guard=selected))
        return dict(starts=len(calls),complete=quoted.quote_full,bound_rate=quoted.quote_usdc_price,
                    status=quoted.quote_status)
    quoted=drive(env["dispatch"](client,c,plan,method="Order",usdc=opts["usdc"],
        reference_guard=opts["reference_guard"],request=request))
    ok=quoted.quote_full and permit("finish")
    at_review=False
    if ok:
        review=REVIEW["bind_pair"](handles[0],quoted)
        clock.ns+=35_000_000
        checked=REVIEW["recheck"](quoted,plan,review,clock.time(),clock.ns,
                clear_quote=env["clear_quote"],quote_problem=env["quote_problem"])
        at_review=checked.quote_full and permit("review")
    clock.ns+=50_000_000
    at_close=at_review and permit("publish")
    if scenario=="queued":
        assert calls==[("entry",1_150_000_000),("sale",3_275_000_000)] and at_close
        nominal=tuple(round((v-10_000)*CLOCK) for v in (quoted.quote_at,quoted.exit_quote_at))
        assert nominal[0]==CLOCK and nominal[1]<=calls[1][1]
        return dict(leg_clock_offsets_ns=nominal,actual_handoff_offsets_ns=[t for _,t in calls],
                    evidence_through_ns=check.stamp[1])
    return dict(starts=len(calls),blocked=blocked,full=quoted.quote_full,
                reviewed=at_review,current=at_close,release_valid_at_10=release_valid)


def verify():
    allowed=exercise("control")
    assert allowed==dict(starts=2,blocked=[],full=True,reviewed=True,current=True,
                         release_valid_at_10=dict.fromkeys(GUARD["STEPS"],True))
    staged=exercise("control",reader="native")
    refusal=exercise("control",reader="native_callback")
    assert staged["complete"] and staged["bound_rate"] is None
    assert refusal["starts"]==0 and refusal["status"]=="invalid reference preview"
    results={}
    for scenario,step,n in (("issuer","entry",0),("stale_entry","entry",0),("stale_sale","sale",1),
                            ("stale_review","review",2),("stale_publish","publish",2),
                            ("late_mint","entry",0),("late_rate","entry",0),
                            ("inside_callback","entry",0)):
        proposed=exercise(scenario)
        original=exercise(scenario,reader="dispatcher")
        assert proposed["starts"]==n and proposed["blocked"]==[step] and not proposed["current"],scenario
        assert original["release_valid_at_10"][step] is (scenario=="issuer"),scenario
        if scenario in ("late_mint","late_rate"):
            assert original["starts"]==1 and not original["full"]
        else:
            assert original["current"]
        results[scenario]=dict(guarded=proposed,dispatcher_only=original)
    return dict(native_order=staged,native_plus_preview_guard=refusal,
        native_size=600000,reference_size=750000,smaller=exercise("low"),
        dispatcher_control=allowed,queued=exercise("queued"),challenges=results,external_requests=0)


if __name__=="__main__":
    print(verify())
