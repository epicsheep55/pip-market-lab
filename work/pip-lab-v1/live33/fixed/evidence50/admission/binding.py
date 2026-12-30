"""Positive local eligibility with a fabricated clock, no connected client or study initialization."""
import ast
from decimal import Decimal,ROUND_DOWN,ROUND_CEILING
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as Box
from collections import namedtuple
from dataclasses import dataclass
import math

FIXED=Path(__file__).resolve().parents[2]
PREFIX="operator/trial02/"
CANDIDATE="6ab506d2386fa611c10dbdf27144067b1bca92f2f1d2f778208572325fbf12ee"
PINS={
    "routing/control/dispatcher.py":"0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
    PREFIX+"data/reference_rate.py":"37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
    PREFIX+"data/reference_deadline.py":"b22cc92cf632ece2311764a8704a9796a09314b7d6961c9fc5b97b4d250c9af1",
    PREFIX+"data/route_preview.py":"efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    PREFIX+"data/select_preview.py":"355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12",
    PREFIX+"agents/trade.py":"c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    PREFIX+"core/limits.py":"17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb",
    PREFIX+"core/pipeline.py":"ee62dfeae4c93f650512806f03a84eaa80d248c1022911dfbbbada5528c55090",
}


def parts(text,names,scope,methods=()):
    # Copy only named, synchronous definitions from reviewed bytes.
    tree=ast.parse(text)
    body=[a for a in tree.body if isinstance(a,(ast.FunctionDef,ast.ClassDef)) and a.name in names]
    if methods:
        item=next(a for a in tree.body if isinstance(a,ast.ClassDef) and a.name=="Attempt")
        body.extend(a for a in item.body if isinstance(a,ast.FunctionDef) and a.name in methods)
    nodes=ast.Module(body=body,type_ignores=[])
    assert len(body)==len(names)+len(methods)
    assert not any(isinstance(x,(ast.Import,ast.ImportFrom,ast.AsyncFunctionDef)) or
            isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name in ("start","acquire") for x in ast.walk(nodes))
    exec(compile(nodes,"inert_checked_definitions","exec"),scope)
    if methods:
        scope["Attempt"]=type("LocalSelection",(),{name:scope[name] for name in methods})
    return scope


def source(name):
    path=name if name in PINS else PREFIX+name
    data=(FIXED/path).read_bytes()
    if sha256(data).hexdigest()!=PINS[path]:
        raise ValueError("Changed dependency "+path)
    return data.decode()


def proof(candidate):
    assert sha256(candidate.encode()).hexdigest()==CANDIDATE
    timebox=Box(us=1_000_000_000,ns=101_000_000_000)
    readings=lambda:(timebox.us,timebox.ns)
    timer=Box(time=lambda:timebox.us/1e6,monotonic=lambda:timebox.ns/1e9)
    clock=lambda:(timer.time(),timebox.ns)
    base=dict(Fraction=Fraction,Decimal=Decimal,dataclass=dataclass,math=math,time=timer,
        Candidate=object,Plan=namedtuple("Plan","amount slip gas_usd"),Limits=object,USDC="unit",
        WSOL="other",TOKEN_PROGRAM="standard",TOKEN_2022="other_program",Unavailable=ValueError)
    rate=parts(source("data/reference_rate.py"),
        {"Stamp","Proof","_number","_integer","_observation","_stamp","_fresh","capture","reference_usdc"},
        dict(base,PREVIEW_DEX_TTL=90))
    deadline=parts(source("data/reference_deadline.py"),
        {"_Bound","_wall","_tick","_identity","_spent","capture_deadline"},base.copy())
    selector=parts(source("data/select_preview.py"),
        {"_number","disconnected","_reference","preview_rate","reference_options"},base.copy())
    limits=source("core/limits.py")
    assert 'MIN_ENTRY = Decimal("0.50")' in limits and 'MAX_ENTRY = Decimal("1.00")' in limits
    always=lambda *args: True
    missing=lambda *args: ""
    token_rules=dict(number=rate["_number"],migration_problem=missing,canonical_pump_address=always)
    preview=parts(source("data/route_preview.py"),{"params","eligible","priced"},
       dict(base,**token_rules,SLIP=75,DEXES="example"))
    model=Box(eligible=preview["eligible"],priced=preview["priced"],params=preview["params"],
              placeholder=lambda:"inert",BUILD="build")
    route=parts(source("routing/control/dispatcher.py"),{"_preflight","_order_params"},
        dict(base,QUOTE="order",route_preview=model,_COOL={},_EXCLUDE="x",_RAYDIUM=("y",),_SLIP=74))
    trade=parts(source("agents/trade.py"),{"plan_and_limits","make_plan"},
        dict(base,number=rate["_number"],limits_for=lambda b:Box(min_entry=Decimal(".50"),max_entry=Decimal("1.00")),
            ROUND_DOWN=ROUND_DOWN,ROUND_CEILING=ROUND_CEILING,GAS_USD=.02))
    blocking=parts(source("core/pipeline.py"),{"chart_blocks_entry","deferred_quotes"},
        dict(base,REQUIRED={"SNIPER_EXEC"},market_session=always))
    scope=dict(base,**token_rules,REFERENCE=None,clocks=readings,wall=clock,JUP="reference",
          preview=model,route=Box(_order_params=route["_order_params"],_preflight=route["_preflight"]),
          make_plan=trade["make_plan"],recent_sale=always,rug_issues=missing,chart_blocks_entry=blocking["chart_blocks_entry"],
          deferred_quotes=blocking["deferred_quotes"],safety=Box(number=rate["_number"],fresh=lambda stamp,now,ttl:0<=now-stamp<=ttl),
          reference_usdc=rate["reference_usdc"],capture_deadline=deadline["capture_deadline"],
          disconnected=selector["disconnected"],reference_options=selector["reference_options"])
    parts(candidate,{"need","elapsed","market","amount","is_valid","safe_age"},scope,
          ("__init__","guard","valid","safe","prepare"))
    # Literal constants only. No top-level imports, file access, registration or client work.
    for expr in ast.parse(candidate).body:
        if isinstance(expr,ast.Assign) and isinstance(expr.targets[0],ast.Name):
            if expr.targets[0].id=="REFERENCE":
                assert expr.value.func.id=="dict" and not expr.value.args
                scope["REFERENCE"]={k.arg:ast.literal_eval(k.value) for k in expr.value.keywords}
            if expr.targets[0].id=="METHODS":
                assert all(isinstance(x,(ast.BinOp,ast.Constant,ast.Add)) for x in ast.walk(expr.value))
                # Concatenation order rather than breadth-first traversal.
                scope["METHODS"]="".join(z.strip(" '") for z in ast.unparse(expr.value).split("+"))
    assert scope["METHODS"]=="ABBABAABABBA"
    class Inert:
        auth=None
        params=headers=cookies={}
        follow_redirects=False
        def build_request(self,verb,endpoint):
            assert verb=="GET" and endpoint in ("build","order")
            return Box(headers={})
    controls=0
    def prepare(i,*,liquidity=1000,btc=0,age=1,price=Decimal(1),cycle_delta=0,decimals=6):
        token=Box(source="live",dex_id="pumpswap",mint="example",pair="pool",quote_mint="unit",
            mint_decimals=decimals,token_program="standard",mint_check="verified",migration_verified=True,
            migration_source="Solana finalized · PumpSwap",contract_safe=True,price=1.,flow_at=999,sale_at=999,
            macro_at=999,audit_at=999,observed_at=995,migration_at=999,btc_change_pct=btc,
            volatility_pct=2,sol_change_pct=0,dev_rugs=False,dev_dumps=False,whale_wallets=3,
            liquidity_usd=liquidity)
        stamp=rate["Stamp"](999,100_000_000_000,age,0)
        proof=rate["capture"](token,cycle=i+cycle_delta,slot=123,raw_usdc=price,block=123,
                              price_clock=stamp,mint_clock=stamp)
        f=Box(position=i,stage=readings(),phase="pricing",open=always,suspended=set(),base=(999_000_000,100_000_000_000))
        item=scope["Attempt"](Inert(),f,1,token,trade["make_plan"](token,scope["REFERENCE"]),proof,readings())
        f.active=item
        return item,item.prepare()
    variants=[]
    for i,arm in enumerate(scope["METHODS"],1):
        for liquidity,btc,amount,gas in [(1000,0,500000,.02),(50000,0,750000,.02),
                (100000,0,1000000,.02),(100000,-3,500000,.03)]:
            a,passed=prepare(i,liquidity=liquidity,btc=btc)
            assert passed and a.safe() and a.raw==amount and a.plan.gas_usd==gas
            assert (a.method,a.bps)==(("Order",74) if arm=="A" else ("Build",75))
            controls+=1
            if i<=2:
                variants.append([a.method,a.bps,amount,gas])
    denials=0
    for i in [1,2]:
        for invalid in (dict(price=Decimal("1.006")),dict(age=30),dict(cycle_delta=1),dict(decimals=None)):
            assert not prepare(i,**invalid)[1]
            denials+=1
        a,passed=prepare(i)
        assert passed
        a.f.phase="review"
        timebox.us+=28_500_000
        timebox.ns+=28_500_000_000
        assert not a.valid(readings())
        timebox.us-=28_500_000
        timebox.ns-=28_500_000_000
        denials+=1
    return dict(conditional_positives=controls,negative_controls=denials,source_examples=variants,
        limitations="Eligibility prerequisites, address checks, immutable public header inputs and disconnected state are stipulated. No provider, transaction or ballot was tested.")
