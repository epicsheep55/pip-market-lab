"""Trial02 eligibility compared with the reduced study, without a client or application import."""
from __future__ import annotations
import ast
from collections import Counter
from dataclasses import dataclass, field, replace
from fractions import Fraction
import json
import math
from pathlib import Path
from types import SimpleNamespace as NS

FIXED = Path(__file__).resolve().parents[3]
TRIAL = FIXED / "operator/trial02"


def source(path):
    return ast.parse(path.read_bytes())


def load():
    clock = NS(now=1000.)
    valid = lambda x: type(x) is str and x.startswith("lab_")
    e = dict(__name__="__main__", dataclass=dataclass, field=field, replace=replace,
             math=math, Fraction=Fraction, USDC="lab_usd", WSOL="lab_sol",
             TOKEN_PROGRAM="lab_legacy", TOKEN_2022="lab_new", SKIP=set(),
             mint_address=valid, market_checks=NS(mint_address=valid),
             canonical_pump_address=lambda c:c.pair == c.mint+"_pool",
             time=NS(time=lambda:clock.now, monotonic=lambda:clock.now-950.,
                     monotonic_ns=lambda:round((clock.now-950.)*10**9)))

    def select(name, choices, root=TRIAL):
        wanted = set(choices.split())
        nodes = [n for n in source(root / (name+".py")).body if
                 isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in wanted
                 or isinstance(n,ast.Assign) and ast.unparse(n.targets[0]) in wanted]
        assert len(nodes) == len(wanted), name
        exec(compile(ast.Module(nodes,[]), "<isolated "+name+">", "exec"), e)

    select("core/models", "Candidate MAX_AGE AGENTS ROLE_NAMES VETOES APPROVALS")
    select("agents/common", "fresh number vote missing")
    select("agents/proof", "count recent_sale migration_problem MIGRATION_TTL volume_complete dev_complete")
    select("agents/risk", "MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues rug_guard macro_chief")
    select("agents/market", "entry_signal ENTRY_READY accumulation_signal volume_signal turnover_multiple")
    select("agents/strength", "MARKET ORIGINAL REQUIRED WARNINGS warning")
    select("core/opportunities", "quote_order trigger")
    select("data/issuer_status", "OFF_CURVE PUMP_SHARING PUBLIC_SIGNATURES PUBLIC_DETAILS "
                                "DEEP_SIGNATURE_LIMIT DEEP_DETAIL_LIMIT SIGNER_LIMITS")
    select("core/pipeline", "market_session chart_blocks_entry deferred_quotes below_quote_threshold "
                            "keep_creator_probe unreachable")
    select("data/review_memory", "directional_counts measured_surge")
    select("data/feeds", "rotate_warned_lead _entry_hint _active_pool _active_total _watch_snapshot "
                         "_count _flow_lead _directional _cost_hint _rank _shortlist _warming_lead")
    select("data/entry_quotes", "clear_quote")
    select("data/creator", "CreatorWarnings _note")
    select("data/route_preview", "eligible priced")
    select("data/select_preview", "_number disconnected _reference preview_rate reference_options")
    select("execution/screen/public_safety", "BUDGET SafetyResult _scope _eligibility _warning "
                                             "_result _time_left retain_tape", FIXED)
    select("robustness/observations/public_observations", "_ready", FIXED)
    select("routing/control/dispatcher", "_current", FIXED)
    select("opportunity/discovery/discover", "_identity", FIXED)
    rank, = [n for n in ast.walk(source(FIXED / "opportunity/discovery/discover.py"))
             if isinstance(n,ast.FunctionDef) and n.name == "rank"]
    e["Counter"] = Counter
    e["f"] = NS(**{key:e[key] for key in ("SKIP","mint_address","fresh","MAX_AGE",
                                          "USDC","WSOL","_shortlist")},record_volume=lambda *_:{})
    exec(compile(ast.Module([rank],[]),"<isolated discovery rank>","exec"),e)
    e["route_preview"] = NS(eligible=e["eligible"], priced=e["priced"])
    e["reference_usdc"] = lambda c,proof,**kw:1. if proof is True else None

    def method(path,name):
        fn, = [n for n in ast.walk(source(path)) if isinstance(n,ast.AsyncFunctionDef) and n.name == name]
        return fn
    route = method(TRIAL / "core/pipeline.py","_routes")
    root, = [n for n in route.body if isinstance(n,ast.If) and "rug_issues" in ast.unparse(n.test)]
    gates = {}
    for key in ("safety","sale","availability","chart","defer"):
        gates[key] = compile(ast.Expression(root.test),"<trial02 _routes gate>","eval")
        root = root.orelse[0]
    macro, = [n.test for n in method(FIXED / "robustness/observations/public_observations.py",
                                     "observe").body if isinstance(n,ast.If) and
              "btc_change_pct" in ast.unparse(n.test)]
    feed = method(TRIAL / "core/pipeline.py","live_cycle")
    warning_rules = [n for n in ast.walk(feed) if isinstance(n,ast.Assign)
                     and ast.unparse(n.targets[0]) in ("feeds.funded_search","feeds.issuer_warnings")]
    assert len(warning_rules) == 2
    return (e, clock, gates, compile(ast.Expression(macro),"<macro gate>","eval"),
            compile(ast.Module(warning_rules,[]),"<discovery rules>","exec"))


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    e, clock, gates, macro, rules = load()
    c = e["Candidate"]("lab_asset","LAB",1.,995.,pair="lab_asset_pool",dex_id="pumpswap",
        quote_mint="lab_usd",mint_decimals=6,token_program="lab_legacy",mint_check="verified",
        audit_at=999.,mint_disabled=True,freeze_disabled=True,contract_safe=True,top10_pct=40,
        largest_pct=10,lp_locked_pct=99,liquidity_usd=25000,age_minutes=10,creator="lab_creator",
        seller_wallets=1,flow_at=999.,sale_at=998.,migration_verified=True,migration_at=998.,
        migration_mint="lab_asset",migration_pool="lab_asset_pool",migration_source="Solana finalized · PumpSwap",
        volume_5m=1500,buys_5m=12,sells_5m=8,closes=(.95,.98,1.),change_5m=3.,
        macro_at=999.,btc_change_pct=0.,sol_change_pct=0.,volatility_pct=5.)
    ref = dict(mode="live",execution="real",protective_stops_active=False,reference_only=True,
               funded=False,connected=False,armed=False,authorized=False,pending=False,
               positions=[],stale=[],halt_until=0)
    market = dict(ref,armed=True,funded=True,authorized=True,connected=True,reference_only=False,
                  entry_strategy=e["MARKET"])

    def route(t,book=ref,defer=False):
        local = dict(token=t, book=book, defer=defer)
        return next((key for key,expr in gates.items() if eval(expr,e,local)), "pass")

    def retained(t, warnings=None):
        before = replace(t,flow_at=None,sale_at=None,seller_wallets=None,macro_at=None,
                         btc_change_pct=None,sol_change_pct=None,volatility_pct=None)
        reason = e["_eligibility"](before, True, 8)
        if reason != "ready":
            return NS(reason=reason)
        first = e["_result"](0,8,49.,before,True,"ready")
        return e["retain_tape"](first,t,warnings={} if warnings is None else warnings)

    def selector(t):
        return e["reference_options"](ref,t,.5,mode="live",watching=True,
            disarmed=lambda:True,cycle=8,proof=True,clock=lambda:(clock.now,e["time"].monotonic_ns()),
            reference_usdc=e["reference_usdc"],eligible=e["eligible"],priced=e["priced"])

    def passes_selector(t, args=None):
        if args is None:
            args = selector(t)
        if not args:
            return False
        e["_current"](t,clock.now)
        return args["reference_guard"](t,args["usdc"])

    def rug_vote(t, voter="rug_guard"):
        job = e[voter](NS(token=t,now=clock.now,halted=False,equity=8.,limits=NS(floor=1.)))
        try:
            job.send(None)
        except StopIteration as done:
            return done.value["vote"]
        raise AssertionError("unexpected asynchronous action")

    assert e["VETOES"] == {"RUG_GUARD","MACRO_CHIEF"}
    assert route(c) == "pass" and rug_vote(c) == "YES" and e["_ready"](c,1000)
    assert retained(c).reason == "ready" and passes_selector(c)
    failures = {}
    for label, changes in {
        "audit_age":dict(audit_at=399.99), "observation_age":dict(observed_at=879.99),
        "contract":dict(contract_safe=None), "mint_enabled":dict(mint_disabled=False),
        "freeze_enabled":dict(freeze_disabled=False), "largest":dict(largest_pct=10.01),
        "top_ten":dict(top10_pct=40.01), "distribution":dict(largest_pct=2),
        "lp_lock":dict(lp_locked_pct=98.99), "depth":dict(liquidity_usd=24999),
        "age":dict(age_minutes=9.9), "rug":dict(dev_rugs=1), "dump":dict(dev_dumps=1)
    }.items():
        t = replace(c,**changes)
        assert e["rug_issues"](t,1000) and route(t) == "safety" and rug_vote(t) == "NO"
        failures[label] = retained(t).reason
        assert failures[label] != "ready"
    for label, changes in {
        "no_creator":dict(creator=""), "no_seller":dict(seller_wallets=0),
        "bool_seller":dict(seller_wallets=True), "old_sale":dict(sale_at=879.99),
        "old_flow":dict(flow_at=879.99,sale_at=879.99), "future_flow":dict(flow_at=1001),
        "sale_after_flow":dict(flow_at=997)
    }.items():
        t = replace(c,**changes)
        assert not e["recent_sale"](t,1000) and route(t) == "sale" and rug_vote(t) == "NO"
        failures[label] = retained(t).reason
        assert failures[label] in ("creator_missing","sale_missing")

    # The reduced selector alone has narrower responsibilities than the screening handoff.
    expiry = {}
    for field, boundary in (("sale_at",880.),("audit_at",400.)):
        saved = retained(replace(c,**{field:boundary}))
        assert saved.reason == "ready" and route(saved.candidate) == "pass"
        initial = selector(saved.candidate)
        assert initial and passes_selector(saved.candidate, initial)
        clock.now = 1000.25
        assert passes_selector(saved.candidate) and passes_selector(saved.candidate, initial)
        expiry[field] = route(saved.candidate)
        assert retained(saved.candidate).reason != "ready"
        clock.now = 1000.
    assert expiry == {"sale_at":"sale","audit_at":"safety"}

    chart = replace(c,closes=())
    assert e["trigger"](chart) == "Need recent closes" and e["trigger"](c) == e["ENTRY_READY"]
    assert route(chart) == "pass" and retained(chart).reason == "ready"
    assert route(chart,market) == "chart" and route(c,market) == "pass"
    assert route(chart,dict(ref,funded=True)) == "pass"
    assert route(c,defer=True) == "defer"
    for change in (dict(halt_until=1001),dict(stale=["synthetic"]),dict(positions=[0,1,2])):
        assert route(c,dict(ref,**change)) == "availability"
    armed = dict(market,entry_strategy=e["ORIGINAL"])
    assert not e["deferred_quotes"]([chart],ref,4,1000)
    assert e["deferred_quotes"]([chart],armed,4,1000) == {0}
    assert e["deferred_quotes"]([chart],armed,5,1000) == set()

    def discovery(book):
        feeds = NS()
        operator = NS(watching=True,status={},warning_ready=True,issuer_warnings=frozenset({c.mint}))
        exec(rules,e,dict(view=book,self=operator,feeds=feeds))
        return feeds.issuer_warnings
    assert discovery(ref) == discovery(dict(ref,funded=True)) == frozenset()
    warn = discovery(market)
    assert warn == {c.mint}
    leads = [c]+[replace(c,mint=f"lab_{i}",pair=f"lab_{i}_pool",migration_mint=f"lab_{i}",
                         migration_pool=f"lab_{i}_pool") for i in range(1,4)]
    assert e["quote_order"](leads[:2],set(),1000,market=True,issuer_warnings=warn) == [1,0]
    assert e["quote_order"](leads[:2],set(),1000,market=False,issuer_warnings=warn) == [0,1]
    for ago, expected in ((1,leads[3]),(9,leads[3]),(10,c)):
        picked = e["rotate_warned_lead"](leads[:3],leads,warn,{c.mint:20-ago},{},(),20,1000)
        assert picked[0] == expected and picked[1:] == leads[1:3]
    # An extra unranked identity collides with the second slot's pool. The fourth
    # otherwise valid candidate cannot fill that slot after the identity check.
    pool = [replace(lead,volume_5m=5000-i*1000) for i,lead in enumerate(leads)]
    pool.append(replace(pool[1],mint="lab_duplicate",volume_5m=1000))
    assert e["_shortlist"](pool,3,1,{},funded_search=False) == pool[:3]
    history = {(t.mint,t.pair,t.dex_id,t.quote_mint):[(940.,.95),(965.,.98)] for t in pool}
    discovery_state = NS(history=history,position=1,reviewed={},identities={},health={},client=None,
                         stop=False,_watched={})
    kept = e["rank"](discovery_state,{t.mint:t for t in pool},{})
    assert discovery_state.health == dict(expired=0,invalid=2,ranked=3,slots="1,3")
    assert [t.mint for t in kept] == [pool[0].mint,pool[2].mint]
    assert e["quote_order"](kept,set(),1000,market=False,issuer_warnings=warn) == [0,1]
    order = e["quote_order"](kept,set(),1000,market=True,issuer_warnings=warn)
    assert order == [1,0]
    assert e["rotate_warned_lead"](kept,pool,warn,{c.mint:19},{},(),20,1000) is kept
    flagged = replace(c,dev_status="issuer sale")
    assert e["warning"](flagged) and not e["rug_issues"](flagged,1000)
    assert route(flagged) == "pass" and retained(flagged).reason == "ready"
    memory = {}
    e["_warning"](c,memory,sold=True)
    assert retained(c,memory).reason == "adverse_warning"
    for key,value in (("btc_change_pct",-6),("sol_change_pct",-10),("volatility_pct",20)):
        t = replace(c,**{key:value})
        assert not eval(macro,e,{"macros":vars_from_macro(t)})
        assert route(t) == "pass" and retained(t).reason == "ready" and rug_vote(t,"macro_chief") == "NO"
    return dict(rejected_at_handoff=failures, selector_after_wait=expiry,
                chart={"disconnected":route(chart),"funded_market":route(chart,market)},
                warning_rotation_age=[1,9], warning_kept_age=10, macro_thresholds_block_tape=3,
                discovery=discovery_state.health, market_order=[(1,3)[i] for i in order])


def vars_from_macro(c):
    return {k:getattr(c,k) for k in ("btc_change_pct","sol_change_pct","volatility_pct")}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
