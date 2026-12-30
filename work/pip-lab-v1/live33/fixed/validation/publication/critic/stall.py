"""One artificial watch-only reference. No app imports, real clocks or providers."""
from __future__ import annotations
import ast
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[2] / "operator/trial01"
PINS = {
    "core/models": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/pipeline": "617848dabbcc18ade1f42f8771e012c7ba5b50df305e52002235238b9542cc67",
    "core/quote_monitor": "d18b6fd591a352674922f6123b171e567cf26480d0106b11942e4af3c6ad217b",
    "core/health": "d63f2c29c108fd6d3cfb2343d9e1223128ece78a7f0092afc4f9beb99b9b6c10",
    "agents/common": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "agents/proof": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "data/route_preview": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "data/reference_rate": "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
    "data/entry_quotes": "bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1",
    "data/select_preview": "355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12",
    "data/recheck": "752438ca6a201916a83621086ad9e605350414d74410f94b0e980ba3f3d7249c",
    "dashboard/web/app.js": "c6ad6c5ca28d7a9e36afa10ef291dc56ef1afcacc745f4038a26c74da74ee7c1",
}


def need(ok, why):
    if not ok:
        raise AssertionError(why)


def source(name):
    raw = (TRIAL / (name if name.endswith(".js") else name+".py")).read_bytes()
    need(sha256(raw).hexdigest()==PINS[name], name)
    return raw.decode()


def select(e, name, names):
    selected = [n for n in ast.parse(source(name)).body if
                (n.targets[0].id if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
                 else getattr(n,"name",None)) in names.split()]
    need(len(selected)==len(names.split()), name+" definitions")
    exec(compile(ast.Module(selected,[]),name,"exec"),e)


def environment():
    e = dict(__name__="__main__", dataclass=dataclass, replace=replace, Decimal=Decimal,
             math=math, Fraction=Fraction, WSOL="native", USDC="stable", TOKEN_PROGRAM="legacy",
             TOKEN_2022="v2", canonical_pump_address=lambda c: c.pair=="artificial-pool")
    select(e,"core/models","Candidate Plan GAS_USD MAX_SLIPPAGE_PCT SWAP_FEE_PCT")
    select(e,"agents/common","number fresh")
    select(e,"agents/proof","QUOTE_TTL MIGRATION_TTL count quote_problem migration_problem")
    select(e,"data/route_preview","eligible priced")
    select(e,"data/entry_quotes","clear_quote")
    select(e,"data/recheck","bind_pair _PAIR _snapshot recheck INVALID MISSING")
    select(e,"data/reference_rate","PREVIEW_DEX_TTL Stamp Proof _number _integer _observation _stamp "
           "_fresh capture reference_usdc")
    selector = e.copy()  # The selector and rate proof have different _number contracts.
    select(selector,"data/select_preview","_number disconnected _reference preview_rate reference_options")
    e["reference_options"] = selector["reference_options"]
    select(e,"core/quote_monitor","_time summarize_quotes validated_monitor")
    health = e.copy()
    select(health,"core/health","_integer _fresh _quote_state")
    e["state"] = lambda s,now: health["_quote_state"](s,now,True,True,True,False)
    return e


def fixture(e, *, details=False):
    c = e["Candidate"]("artificial-token","LAB",.001,999.,pair="artificial-pool",
        dex_id="pumpswap",quote_mint="stable",token_program="legacy",mint_check="verified",
        mint_decimals=6,contract_safe=True,migration_verified=True,migration_at=1000.,
        migration_mint="artificial-token",migration_pool="artificial-pool",
        migration_source="Solana finalized · PumpSwap")
    stamp = e["Stamp"](1000.,1_000_000_000_000,0,0.)
    proof = e["capture"](c,cycle=7,slot=100,block=100,raw_usdc=1,price_clock=stamp,mint_clock=stamp)
    book = dict(mode="live",execution="real",protective_stops_active=False,connected=False,
                armed=False,authorized=False,pending=False,funded=False,positions=[],stale=[],
                halt_until=0,reference_only=True)
    callbacks = []
    at = 1000.25
    def clock():
        return at, int(at*1e9)
    opts = e["reference_options"](book,c,.5,mode="live",watching=True,disarmed=lambda:True,
        cycle=7,proof=proof,clock=clock,reference_usdc=e["reference_usdc"],eligible=e["eligible"],
        priced=e["priced"],on_selected=callbacks.append)
    need(opts and opts["reference_guard"](c,1.) and len(callbacks)==1, "not selected")
    token = replace(c,quote_full=True,quote_status="verified",quote_at=1001.,exit_quote_at=1002.,
        entry_quote_raw=500000,tokens_quote_raw=490000000,return_quote_raw=480000,impact_pct=.25,
        quote_pool=c.pair,quote_mint_in_scope=c.mint,quote_usdc_price=opts["usdc"])
    plan, guard = e["Plan"](.5,1), e["bind_pair"](callbacks[0],token)
    def check():
        now,tick = clock()
        return e["recheck"](token,plan,guard,now,tick,clear_quote=e["clear_quote"],
                            quote_problem=e["quote_problem"])
    at = 1003.
    need(check() is token, "review")
    row = dict(cycle=7,at=at,source="live",reference_only=True,approved=False,entered=False,
               quote_coverage=True,quote_status="Two-way quote checked",quote_check="Two-way quote checked")
    # Replay only the status pair_times assignment. All identifiers are artificial.
    lines = source("core/pipeline").splitlines()
    env = dict(pair_times=[],scan=row,token=token)
    exec("\n".join(s[20:] for s in lines[926:928]),env)
    row = row | env["pair_times"][0]
    at = 1030.
    need(check() is token, "inclusive 30-second mint expiry")
    at = 1030.125
    need(not check().quote_full, "mint expiry just exceeded")
    at = 1034.
    need(e["reference_usdc"](token,proof,cycle=7,now=at,tick_ns=clock()[1]) is None
         and not check().quote_full and not e["quote_problem"](token,plan,at), "31-second stall")
    return (row,token,proof) if details else row


def status(e, rows, at=1034.):
    s = dict(mode="live",paper=False,cycle=7,at=at,scans=rows,risk_outage=False)
    s["quote_monitor"] = e["summarize_quotes"](s)
    return s


def browser(samples):
    """Only the frozen pure display helpers, without DOM, app, wall clock or network."""
    code = source("dashboard/web/app.js").splitlines()
    js = "\n".join([code[209],*code[230:357]])
    data = [(dict(cycle=s["cycle"],at=s["at"],risk_outage=False,
                  **({"quote_monitor":s["quote_monitor"]} if "quote_monitor" in s else {})),
             [{k:r[k] for k in ("quote_coverage","quote_status","quote_check") if k in r} for r in s["scans"]],
             now) for s,now in samples]
    js += ("\nconsole.log(JSON.stringify("+json.dumps(data,allow_nan=False)+
           ".map(([s,r,t])=>quoteReviewInfo(s,r,true,t))));")
    proc = subprocess.run(["node","--no-addons","-"],input=js.encode(),capture_output=True,
                          check=True,timeout=12)
    return json.loads(proc.stdout)


def verify():
    e = environment()
    row = fixture(e)
    s = status(e,[row])
    need(e["validated_monitor"](s)["fresh_until"] == 1061., "original pair expiry")
    need([e["state"](s,t) for t in (1034.,1061.,1061.125)]==["recent","recent","expired"],
         "original health")
    shown = browser([(s,1034.),(s,1061.),(s,1061.125)])
    need("expiry still ahead" in shown[0]["note"] and "expires now" in shown[1]["note"]
         and shown[2]["label"]=="Expired", "original display")
    return dict(review=1003.,publish=1034.,proof_until=1030.,reported_until=1061.,
                state=e["state"](s,1034.),browser=shown[0]["note"])


if __name__=="__main__":
    print(verify())
