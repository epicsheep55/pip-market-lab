"""Inert timing tests. Extract definitions only. No application imports or transport."""
from __future__ import annotations
import ast
from contextlib import nullcontext
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace as Box
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
TRIAL = FIXED/"operator/trial02"
SNAPSHOT = "5aa0a41fb3d55a62f337093ed4564c09e7429faf6a3ec9f7a1ac4cde6bf865f1"
REVISED = "7617dc04b7dae7c9205f2316ff891e48904b2fcdd9100aa0a77d6bce351285a9"
LIMIT = 30_000_000_000


def check(ok, label):
    if not ok:
        raise AssertionError(label)


def at(seconds):
    return round(seconds*1e6),round(seconds*1e9)


class Clock:
    def set(self,t):
        self.stamp = t
        self.queue = []
    def clocks(self):
        if self.queue:
            self.stamp = self.queue.pop(0)
        return self.stamp
    def time(self):
        return self.stamp[0]/1e6
    def wall(self):
        return self.time(), self.stamp[1]


def extract(e, name, wanted):
    raw = (TRIAL/(name+".py")).read_bytes()
    selected = [n for n in ast.parse(raw).body if
        (n.targets[0].id if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)
         else getattr(n,"name",None)) in wanted.split()]
    check(len(selected)==len(wanted.split()),"definitions "+name)
    exec(compile(ast.Module(selected,[]),name,"exec"),e)


def check_excerpts(name,digest,functions,loop=None):
    """Retain the first result if a later integration supersedes the public draft."""
    path=FIXED/"operator/study"/name
    if not path.is_file() or sha256(path.read_bytes()).hexdigest()!=digest:
        return
    src=path.read_text("utf8")
    module=ast.parse(src)
    cls,=[n for n in module.body if isinstance(n,ast.ClassDef) and n.name=="Attempt"]
    for k,code in functions.items():
        body=cls.body if code.startswith(" ") else module.body
        original,=[n for n in body if getattr(n,"name",None)==k]
        check(ast.dump(original)==ast.dump(ast.parse(dedent(code)).body[0]),"excerpt "+k)
    if loop:
        check(loop in src,"final loop excerpt")


def setup(candidate=False):
    clock = Clock()
    e = dict(__name__="__main__",dataclass=dataclass,replace=replace,Fraction=Fraction,
             math=math,Decimal=Decimal,USDC="stable",WSOL="native",TOKEN_PROGRAM="legacy",
             TOKEN_2022="v2",canonical_pump_address=lambda c:c.pair in ("pool","pool2"),time=clock,
             clocks=clock.clocks,wall=clock.wall,patch=patch,asyncio=Box(timeout=lambda _:nullcontext()),
             capture_split=lambda:nullcontext([]),JUP="artificial",METHODS="AB",
             REFERENCE=dict(mode="live",execution="real",reference_only=True,cash=10.,equity=10.,
                       protective_stops_active=False,armed=False,pending=False,authorized=False,
                       connected=False,funded=False,positions=[],stale=[],halt_until=0))
    extract(e,"core/models","Candidate Plan GAS_USD SWAP_FEE_PCT MAX_SLIPPAGE_PCT MAX_AGE")
    extract(e,"agents/common","number fresh")
    extract(e,"agents/risk","rug_issues MIN_AGE_MINUTES MIN_DEPTH MIN_LOCKED MAX_TOP10 MAX_SINGLE")
    extract(e,"agents/proof","count quote_problem recent_sale migration_problem QUOTE_TTL MIGRATION_TTL")
    extract(e,"data/route_preview","priced eligible")
    extract(e,"data/entry_quotes","clear_quote")
    extract(e,"data/reference_rate","Stamp Proof _number _integer _observation _stamp _fresh "
            "capture reference_usdc PREVIEW_DEX_TTL")
    extract(e,"data/reference_deadline","_Bound _wall _tick _spent _identity capture_deadline deadline_at")
    extract(e,"data/recheck","INVALID MISSING _PAIR _snapshot bind_pair recheck")
    selector = e.copy()
    extract(selector,"data/select_preview","_number disconnected _reference preview_rate reference_options")
    e.update(reference_options=selector["reference_options"],disconnected=selector["disconnected"],
             safety=Box(number=e["number"],fresh=e["fresh"]),chart_blocks_entry=lambda *_:False,
             make_plan=lambda *_:e["Plan"](.5,1),deferred_quotes=lambda *_:set(),
             preview=Box(eligible=e["eligible"],priced=e["priced"],placeholder=lambda:"artificial",
                 params=lambda point,a,b,n:dict(amount=str(n),slippageBps="75",dynamicSwap="false")),
             route=Box(_preflight=lambda *_:None,
                 _order_params=lambda c,a,b,n:dict(amount=str(n),slippageBps="74")))
    raw = (FIXED/"dataset/field/collector.py").read_bytes()
    check(sha256(raw).hexdigest()=="205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e",
          "collector changed")
    pair, = [n for n in ast.parse(raw).body if isinstance(n,ast.ClassDef) and n.name=="Pair"]
    pair.body = [n for n in pair.body if getattr(n,"name","")!="start"]
    exec(compile(ast.Module([pair],[]),"collector","exec"),e)
    raw = (HERE/"Before.json").read_bytes()
    check(sha256(raw).hexdigest()==SNAPSHOT,"excerpt changed")
    snapshot=json.loads(raw)
    functions = snapshot["functions"]
    check_excerpts("prototype.py",snapshot["source"],functions)
    if candidate:
        raw = (HERE/"Candidate.json").read_bytes()
        check(sha256(raw).hexdigest()==REVISED,"candidate excerpt changed")
        changed = json.loads(raw)
        functions.update(changed["changed"])
        check_excerpts("candidate.py",changed["source"],functions,changed["loop"])
        e["final_loop"] = compile(dedent(changed["loop"]),"final proof","exec")
    defs = "\n".join(f for f in functions.values() if not f.startswith(" "))
    methods = "\n".join(f for f in functions.values() if f.startswith(" "))
    exec(compile(defs+"\nclass Attempt:\n"+methods,"isolated methods","exec"),e)
    return e


def prepare(e, *, base=970., stage=995.25, age_changes=None, position=1, slot=1, when=None, probe=False):
    clock = e["time"]
    clock.set(when or at(stage))
    c = e["Candidate"]("asset","LAB",.001,994.,pair="pool",dex_id="pumpswap",quote_mint="stable",
        mint_check="verified",token_program="legacy",mint_decimals=6,migration_verified=True,
        migration_at=995.,migration_mint="asset",migration_pool="pool",
        migration_source="Solana finalized · PumpSwap",contract_safe=True,creator="creator",
        audit_at=985.,flow_at=994.,sale_at=993.,macro_at=985.,seller_wallets=2,
        btc_change_pct=0.,sol_change_pct=0.,volatility_pct=1.,mint_disabled=True,freeze_disabled=True,
        largest_pct=5.,top10_pct=30.,lp_locked_pct=100.,liquidity_usd=50000.,age_minutes=60.)
    c = replace(c,**(age_changes or {}))
    if slot==2:
        c = replace(c,mint="asset2",pair="pool2",migration_mint="asset2",migration_pool="pool2")
    stamp = e["Stamp"](995.,at(995.)[1],0,0.)
    proof = e["capture"](c,cycle=position,slot=100,block=101,raw_usdc=1,mint_clock=stamp,price_clock=stamp)
    fence = Box(position=position,stage=at(stage),base=at(base),phase="pricing",open=lambda:True,
                last_leg=None,active=None,suspended=set())
    client = Box(auth=None,follow_redirects=False,params={},cookies={})
    item = e["Attempt"](client,fence,slot,c,e["Plan"](.5,1),proof,at(995.))
    item.receive = None
    ok = item.prepare()
    if probe:
        return ok
    check(ok,"initial preflight")
    return item


def finish(e,item,end,begin=996.):
    """Inject already completed synthetic legs straight into the local collector."""
    clock = e["time"]
    async def dispatch(*args,**kwargs):
        entry = item.entry = at(begin)
        sale = at(begin+2.125)
        item.issued,item.next = 2,490000
        item.pair._entry = (500000,500000000,499000000,*entry,*entry)
        item.pair._sale = (499000000,495000,490000,*sale,*sale)
        item.pair._clock = sale
        clock.set(end)
        return replace(item.c,quote_status="verified",quote_full=True,quote_at=begin,exit_quote_at=begin+2.125,
                       quote_pool=item.c.pair,quote_mint_in_scope=item.c.mint,quote_usdc_price=1.,impact_pct=.2,
                       entry_quote_raw=500000,tokens_quote_raw=499000000,return_quote_raw=490000)
    e["route"].dispatch = dispatch
    co = item.run()
    try:
        co.send(None)
    except StopIteration:
        pass
    else:
        raise AssertionError("unexpected await")
    item.f.phase = "review"


def crossing(e, final):
    item = prepare(e)
    clock = e["time"]
    finish(e,item,at(998.25))
    clock.set(at(999.25))
    check(item.review(clock.stamp).quote_full, "review control")
    clock.queue = [(999999999,999999999999),final]
    record = item.close()
    check(record["event"]=="pair" and record["checks_ok"] and not clock.queue,"close control")
    return record["fresh_now"]


def batch(e, case):
    """Two separately elapsed pairs, both fresh before the final loop."""
    clock = e["time"]
    extra = {"audit_at":404.75} if case=="age" else {}
    items = {i:prepare(e,base=975.,slot=i,age_changes=extra) for i in (1,2)}
    f = items[2].f = items[1].f
    finish(e,items[1],at(998.25))
    f.phase,f.last_leg = "pricing",at(998.125)
    finish(e,items[2],at(1002.5),1000.25)
    clock.set(at(1003.25))
    for item in items.values():
        check(item.review(clock.stamp).quote_full,"late review control")
    rows = {i:dict(attempt=item.close()) for i,item in items.items()}
    check(all(r["attempt"]["fresh_now"] for r in rows.values()),"before final proof")
    if case=="age":
        early,late = at(1004.749998),at(1004.751)
    elif case=="cycle":
        early,late = at(1004.999999),at(1005.)
    else:
        early=late=at(1004.)
    clock.queue = [early,early,late]
    exec(e["final_loop"],dict(e,start=rows,tests=items))
    flags = [r["attempt"]["fresh_now"] for r in rows.values()]
    # Same last stamp after the eligibility checks, with no additional clock reads per row.
    common = clock.clocks()
    single = [v and item.valid(common) for v,item in zip(flags,items.values())]
    return [flags,single]


def stage(e,name,t,changes=None,method=1):
    opts = dict(age_changes=changes,position=method)
    if name=="prepare":
        return prepare(e,when=t,probe=True,**opts)
    item = prepare(e,**opts)
    clock = e["time"]
    if name=="wait":
        clock.set(t)
        item.f.active=item
        return item.safe()
    finish(e,item,t if name=="completion" else at(998.25))
    if name=="completion":
        return item.failed is None
    clock.set(t if name=="review" else at(999.25))
    reviewed = item.review(clock.stamp)
    if name=="review":
        return reviewed.quote_full
    check(reviewed.quote_full,"review before close")
    clock.set(t)
    return item.close()["fresh_now"]


def matrix(e,candidate):
    stages = dict(prepare=996.,wait=998.125,completion=998.25,review=999.25,close=999.5)
    age_count=cycle_count=timing_count=0
    for name,cut in stages.items():
        u,n=at(cut)
        for key,ttl in (("audit_at",600),("flow_at",120),("sale_at",120),("macro_at",600),
                        ("observed_at",90),("migration_at",90)):
            changes={key:cut-ttl}
            if key=="flow_at":
                changes["sale_at"]=cut-ttl
            cases=[((u-1,n-1000),True),((u,n),not candidate),((u,n+1),False),
                   ((u-125000,n+1),False),((u+1,n-125000000),False)]
            for t,want in cases:
                got=stage(e,name,t,changes,method=2 if key in ("sale_at","migration_at","macro_at") else 1)
                check(got is want,(name,key,t,want,got))
                age_count+=1
        for t,want in [((999999999,999999999999),True),(at(1000.),False),
                       ((999999999,1000000000000),False),((1000000000,999999999999),False)]:
            got=stage(e,name,t)
            check(got is want,(name,"cycle",t,want,got))
            cycle_count+=1
    for begin,cut,inclusive in [(996.,1008.,True),(1009.,1015.25,False)]:
        u,n=at(cut)
        for t,want in [((u-1,n-1),True),((u,n),inclusive),((u,n+1),False),((u+1,n-1),False)]:
            item=prepare(e,base=994.)
            finish(e,item,t,begin=begin)
            check((item.failed is None)==want,("dispatch",begin,t,want,item.failed))
            timing_count+=1
    clock=e["time"]
    for k,ttl in (("audit_at",600),("macro_at",600),("sale_at",120)):
        item=prepare(e,age_changes={k:999.-ttl})
        finish(e,item,at(998.25))
        earlier=at(998.5)
        clock.set(at(999.125))
        check(item.valid(earlier) and not item.review(earlier).quote_full,"late review "+k)
        item=prepare(e,age_changes={k:995.625-ttl})
        later=(995375000,995625000001)
        check(not e["safe_age"](item.c,item.anchor,later)
              and e["safe_age"](item.c,(995250000,995500000000),later),"elapsed before handoff "+k)
    return dict(ages=age_count,cycle=cycle_count,pair_and_stage=timing_count,delayed_review=3,anchor_reset=3)


def verify():
    e = setup()
    baseline_matrix=matrix(e,False)
    old = [crossing(e,t) for t in [(999999999,999999999999),at(1000.),at(1000.125)]]
    check(old==[True,True,True],"original race")
    original = e["Attempt"].valid
    e["Attempt"].valid = lambda self,t: e["elapsed"](self.f.base,t)<LIMIT and original(self,t)
    corrected = [crossing(e,t) for t in [(999999999,999999999999),at(1000.),at(1000.125)]]
    check(corrected==[True,False,False],"final stamp gate")
    v = setup(True)
    candidate_matrix=matrix(v,True)
    revised = [crossing(v,t) for t in [(999999999,999999999999),at(1000.),at(1000.125)]]
    check(revised==corrected,"candidate close gate")
    batches = {case:batch(v,case) for case in ("control","cycle","age")}
    check(batches["control"]==[[True,True],[True,True]],"batch control")
    check(batches["cycle"]==batches["age"]==[[True,False],[False,False]],"batch boundary")
    return dict(original_close=old,proposed_close=corrected,candidate_close=revised,batches=batches,
                prototype=baseline_matrix,candidate=candidate_matrix)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
