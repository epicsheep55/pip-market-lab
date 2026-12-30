"""Synthetic study provenance controls. Pure, named source definitions only."""
from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import datetime, UTC
from decimal import Decimal
from fractions import Fraction
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace as NS

FIXED = Path(__file__).resolve().parents[3]
TRIAL = FIXED / "operator/trial02"
NOW = 2000
NS_PER_SEC = 10**9
MINT, POOL, USD, REPORTED, SIGNER = (x*32 for x in "MPURS")


def load():
    # All transaction and address identifiers are invented. SDK text parsing and
    # canonical-address construction are assumptions, not results of this test.
    sdk = NS(from_string=lambda value:value)
    e = dict(__name__="__main__",dataclass=dataclass,field=field,replace=replace,datetime=datetime,
             Decimal=Decimal,Fraction=Fraction,math=math,re=re,defaultdict=defaultdict,
             Pubkey=sdk,Signature=sdk,USDC=USD,WSOL="W"*32,TOKEN_PROGRAM="legacy",
             TOKEN_2022="restricted",canonical_pump_address=lambda c:c.pair == POOL)
    def select(file,names,base=TRIAL,scope=e):
        wanted = set(names.split())
        tree = ast.parse((base/(file+".py")).read_bytes())
        tree.body = [a for a in tree.body if (
            isinstance(a,(ast.ClassDef,ast.FunctionDef)) and a.name in wanted or
            isinstance(a,ast.Assign) and ast.unparse(a.targets[0]) in wanted)]
        if len(tree.body) != len(wanted):
            raise ValueError("Definition mismatch in "+file)
        exec(compile(tree,"<isolated "+file+">","exec"),scope)
    select("core/models","Candidate MAX_AGE")
    select("agents/common","fresh number vote missing")
    select("agents/proof","count migration_problem MIGRATION_TTL recent_sale dev_complete")
    select("agents/risk","rug_issues MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE")
    select("agents/strength","WARNINGS warning identity Point point History usable marks holders")
    select("data/flow_continuity","PAGE")
    select("data/volume_windows","WINDOW")
    select("data/evidence","ADDRESS DECIMAL_AMOUNT LARGE_SWAP_USD MAX_SWAPS _address _positive "
                           "_same_fill _trades _executed _tape _flow_number _history _recent _count")
    e["evidence"] = NS(_tape=e["_tape"],_trades=e["_trades"])
    e["_DATA_ERRORS"] = (ValueError,TypeError,KeyError,OverflowError,ArithmeticError)
    select("robustness/observations/public_observations","_SALE _with_sales",FIXED)
    e["safety"] = NS(fresh=e["fresh"],number=e["number"])
    select("operator/study/release","REFERENCE EIGHT market safe_age elapsed need",FIXED)
    select("data/entry_quotes","_SLIP")
    select("data/route_preview","eligible priced")
    isolated = dict(e)
    select("data/select_preview","_number disconnected _reference preview_rate",scope=isolated)
    e["preview_rate"] = isolated["preview_rate"]
    select("data/reference_rate","Stamp Proof PREVIEW_DEX_TTL _number _integer _observation _stamp "
                                 "_fresh capture reference_usdc")
    select("data/launch_origin","Origin")
    origin = dict(e,_SYSTEM_PROGRAM="1"*32,_SPL=("legacy","restricted"),
        time=NS(time=lambda:NOW,monotonic=lambda:20.),_long_allowed=lambda state:state.permitted,
        launch_origin=NS(Origin=e["Origin"],sharing_address=lambda mint:REPORTED if mint==MINT else ""))
    select("data/creator","_eligible _address _origin_scope _cached_origin",scope=origin)
    e["scope"],e["cached"] = origin["_origin_scope"],origin["_cached_origin"]
    select("data/creator","_note CreatorWarnings")
    select("execution/screen/public_safety","_warning",FIXED)
    feeds = dict(e)
    select("data/feeds","MINT SPL SPL_2022 _address _num _rows _map _pool _concentration "
                        "_contract_ok _audit",scope=feeds)
    e["audit"],e["spl"] = feeds["_audit"],feeds["SPL"]
    screen = ast.parse((FIXED/"execution/screen/public_safety.py").read_bytes())
    inspect, = (m for m in ast.walk(screen) if isinstance(m,ast.AsyncFunctionDef) and m.name=="_inspect")
    assert isinstance(inspect.body[-1],ast.Return)
    e["warning_expr"] = compile(ast.Expression(inspect.body[-1].value),"<screen report warning>","eval")
    return e


def candidate(e):
    return e["Candidate"](MINT,"LAB",1.,1995.,pair=POOL,quote_mint=USD,dex_id="pumpswap",
             creator=REPORTED,age_minutes=10,liquidity_usd=25000,audit_at=1998.,
             contract_safe=True,mint_disabled=True,freeze_disabled=True,lp_locked_pct=99.,
             top10_pct=35.,largest_pct=8.,token_program="legacy",mint_decimals=6,mint_check="verified",
             migration_at=1998.,migration_verified=True,migration_mint=MINT,migration_pool=POOL,
             migration_source="Solana finalized · PumpSwap",macro_at=1997.,btc_change_pct=0.,
             sol_change_pct=0.,volatility_pct=3.)


def trade(i, actor, *, sale=False, value=10, tx=None, when=1999):
    src,dst = (MINT,USD) if sale else (USD,MINT)
    return dict(id="event"+str(i),attributes=dict(
        kind="sell" if sale else "buy",tx_hash=tx or "transaction"+str(i),
        tx_from_address=actor,from_token_address=src,to_token_address=dst,
        block_timestamp=datetime.fromtimestamp(when,UTC).isoformat(),pool_address=POOL,
        is_anomalous=False,volume_in_usd=str(value),from_token_amount="1",to_token_amount="1"))


def signer_proof(e,c):
    report = dict(creator=REPORTED,mint=MINT,tokenProgram="restricted",detectedAt="synthetic-1")
    scope = e["scope"](c,report)
    assert scope == (MINT,POOL,USD,REPORTED,"synthetic-1")
    signer = e["Origin"](SIGNER,"fixture",1,1,scope)
    state = NS(permitted=True,origins={scope:(21.,signer)})
    assert e["cached"](state,c,report) is signer
    for altered,changed in ((replace(c,pair="other"),report),
                            (replace(c,token_program="legacy"),report),
                            (c,dict(report,detectedAt="different")),
                            (c,dict(report,creator="Z"*32))):
        assert e["cached"](state,altered,changed) is None
    state.permitted = False
    assert e["cached"](state,c,report) is None
    state.permitted = True
    state.origins[scope] = (20.,signer)
    assert e["cached"](state,c,report) is None
    return signer.signer


def sales(e):
    c = replace(candidate(e),token_program="restricted",mint_check="verified · restricted routes")
    signer = signer_proof(e,c)
    buys = [trade(i,x*32) for i,x in enumerate("BCDE")]
    sale = trade(4,SIGNER,sale=True,value=250,when=1998)
    rows = buys+[sale]
    public = e["_with_sales"](c,rows,NOW)
    assert public.seller_wallets == 1 and public.sale_at == 1998 and public.flow_at == 1999
    assert public.dev_dumps is None and e["market"](public,NOW)
    # Counterfactual full path given an independent, already-resolved launch signer.
    full, _ = e["_tape"](rows,MINT,signer,set(),NOW,{},pool=POOL,quote=USD,
                         alias=REPORTED,alias_sales={})
    assert full["dev_dumps"] == 1 and full["seller_wallets"] == 0 and full["sale_at"] is None
    assert not e["market"](replace(c,creator=signer,**full),NOW)
    unrelated = e["_with_sales"](c,buys+[trade(4,"Z"*32,sale=True,value=250)],NOW)
    assert e["market"](unrelated,NOW)
    flagged = e["_with_sales"](c,buys+[trade(4,REPORTED,sale=True,value=250)],NOW)
    assert flagged.dev_dumps == 1 and not e["recent_sale"](flagged,NOW)
    for invalid in (buys[:3]+[sale],buys+[sale,trade(5,SIGNER,tx="transaction4")],
                    buys+[trade(4,SIGNER,sale=True,when=1879)],
                    buys+[sale,trade(5,"Z"*32,sale=True,tx="transaction4")]):
        assert not e["recent_sale"](e["_with_sales"](c,invalid,NOW),NOW)
    return public


def report_case(e=None):
    """Reusable, unobserved synthetic inputs for a negative-only history test."""
    if e is None:
        e = load()
    c = candidate(e)
    item = dict(creator=REPORTED,mint="Y"*32,rugged=True,dumped=True)
    report = dict(mint=MINT,creator=REPORTED,tokenProgram=e["spl"],rugged=False,dumped=False,
                  token=dict(isInitialized=True,supply=100,mintAuthority=None,freezeAuthority=None),
                  risks=[],score_normalised=20,markets=[dict(pubkey=POOL,mintA=MINT,mintB=USD,
                             lp=dict(lpLockedPct=99,lpLockedUSD=25000))],
                  topHolders=[dict(owner=x*32,pct=3) for x in "ABCDEFGHJK"],
                  creatorTokens=[item,{},dict(item,rugged=False,dumped=False)])
    rows = [trade(i,x*32) for i,x in enumerate("BCDE")]+[trade(4,"Z"*32,sale=True)]
    return c, report, rows


def supplied_history(e):
    # Compare the same report before and after the public screen's reduction.
    # No report retrieval or stateful inspection runs here.
    c, report, rows = report_case(e)
    item = report["creatorTokens"][0]
    def screen(data):
        audited = e["audit"](c,data,NOW-2)
        return eval(e["warning_expr"],e,dict(audited=audited,data=data,self=NS(warnings={})))
    def history(data):
        return e["_history"]({},data,REPORTED,MINT,NOW)
    public = screen(report)
    assert public == screen(dict(report,creatorTokens=[]))
    assert not e["warning"](public) and not e["dev_complete"](public,NOW)
    assert e["warning"](screen(dict(report,dumped=True)))
    public = e["_with_sales"](public,rows,NOW)
    assert e["market"](public,NOW)
    adverse = history(report)
    assert adverse == dict(dev_rugs=1,dev_dumps=1)
    assert not e["market"](replace(public,**adverse),NOW)
    for altered in (dict(report,mint="Z"*32),dict(report,creator="Z"*32),
                    dict(report,creatorTokens=[dict(item,creator="Z"*32)]),
                    dict(report,creatorTokens=[dict(item,mint=MINT)]),
                    dict(report,creatorTokens=[dict(item,dumped=1,rugged="true")])):
        assert history(altered) == {}
    # Even explicit negative flags for one prior item do not establish completeness.
    clean = history(dict(report,creatorTokens=[dict(item,dumped=False,rugged=False)]))
    assert clean == dict(dev_rugs=0,dev_dumps=0)
    assert not e["dev_complete"](replace(public,**clean),NOW)
    return adverse


def issuer(e,c):
    assert not e["dev_complete"](c,NOW) and not e["warning"](c)
    text = replace(c,dev_status="issuer sale")
    assert e["market"](text,NOW) and e["warning"](text)
    assert not e["warning"](e["_warning"](text,{}))
    for flag in (False,0.0,""):
        malformed = replace(c,dev_dumps=flag)
        assert e["market"](malformed,NOW) and e["warning"](malformed)
    held = {}
    e["_warning"](c,held,sold=True)
    assert e["_warning"](c,held).dev_dumps == 1
    assert not e["market"](replace(c,dev_rugs=1),NOW)
    assert not e["market"](replace(c,dev_dumps=1),NOW)
    def point(t,idx):
        return e["point"](replace(c,observed_at=t-5,audit_at=t-2),idx,t)
    h = e["History"](point(NOW,3),(point(NOW-600,1),point(NOW-300,2)),False,True)
    def holders(history,ref=False):
        ctx = NS(token=c,reference_only=ref,market=history,now=NOW)
        return e["holders"](ctx)["vote"]
    assert holders(h) == "YES"
    assert holders(h,True) == holders(None) == holders(replace(h,flagged=True)) == "NO"
    assert holders(replace(h,previous=(point(NOW-599,1),point(NOW-300,2)))) == "NO"
    assert holders(replace(h,verified=False)) == "NO"


def boundaries(e,c):
    def market(**changes):
        return e["market"](replace(c,**changes),NOW)

    assert market(top10_pct=40.,largest_pct=10.,lp_locked_pct=99.,age_minutes=10,liquidity_usd=25000.)
    for field,value in (("contract_safe",1),("mint_disabled",False),("freeze_disabled",None),
                        ("largest_pct",10.01),("top10_pct",40.01),("lp_locked_pct",98.99),
                        ("age_minutes",9.99),("liquidity_usd",24999.),("creator","")):
        assert not market(**{field:value})
    for key,threshold in (("btc_change_pct",-6),("sol_change_pct",-10),("volatility_pct",20)):
        assert not market(**{key:threshold}) and not market(**{key:True})
        toward = -math.inf if key == "volatility_pct" else math.inf
        assert market(**{key:math.nextafter(threshold,toward)})
    assert not market(flow_at=1997) and not market(seller_wallets=True)
    for key,ttl in (("sale_at",120),("macro_at",600),("audit_at",600),("migration_at",90)):
        assert market(**{key:NOW-ttl})
        assert not market(**{key:NOW-ttl-.01})
    assert not market(migration_pool="different") and not market(migration_verified=None)
    anchor = (1_999_000_000,10*NS_PER_SEC)
    review = (2_000_000_000,11*NS_PER_SEC)
    assert market(observed_at=1909.) and not e["safe_age"](replace(c,observed_at=1909.),anchor,review)
    near = replace(c,sale_at=1880.000001)
    assert e["safe_age"](near,anchor,review)
    assert not e["safe_age"](near,anchor,(review[0],review[1]+1))
    assert not e["safe_age"](replace(c,sale_at=1880.),anchor,review)
    assert not e["safe_age"](replace(c,sale_at=1880.5),anchor,(review[0],review[1]+NS_PER_SEC))

    def preview(t):
        return e["preview_rate"](e["REFERENCE"],t,.5,mode="live",watching=True,disarmed=True,
                now=NOW,rate=1.,eligible=e["eligible"],priced=e["priced"])
    assert preview(c) == 1.
    assert market(migration_source="unverified label")
    for fields in (dict(migration_source="unverified label"),dict(mint_check="missing"),
                   dict(token_program="legacy"),dict(mint_decimals=True),dict(observed_at=1909.)):
        assert preview(replace(c,**fields)) is None
    assert preview(replace(c,token_program="legacy",mint_check="verified")) == 1.
    assert preview(replace(c,migration_at=1910.)) == 1.

    def stamp(age=0,date=0.):
        return e["Stamp"](1998.,20*NS_PER_SEC,age,date)
    def proof(**change):
        args = dict(cycle=7,slot=1000,block=1000,raw_usdc=1,price_clock=stamp(),mint_clock=stamp())
        return e["capture"](c,**(args | change))
    def rate(p, *, t=c, cycle=7, tick=22*NS_PER_SEC):
        return e["reference_usdc"](t,p,cycle=cycle,now=NOW,tick_ns=tick)
    for value in (Decimal(".995"),Decimal("1.005")):
        assert rate(proof(raw_usdc=value)) == float(value)
    for value in (True,1.,Decimal(".994999"),Decimal("1.005001"),Decimal("1.0000000000000001")):
        assert proof(raw_usdc=value) is None
    assert rate(proof(block=820)) == rate(proof(block=1096)) == 1.
    assert proof(block=819) is proof(block=1097) is None
    assert proof(mint_clock=None) is proof(price_clock=None) is None
    assert rate(proof(),cycle=8) is None
    assert rate(proof(),t=replace(c,mint_decimals=7)) is None
    assert rate(proof(),t=replace(c,pair="different")) is None
    for p in (proof(mint_clock=stamp(28,2)),proof(price_clock=stamp(3,58.))):
        assert rate(p) == 1. and rate(p,tick=22*NS_PER_SEC+1) is None
    assert rate(proof(mint_clock=stamp(1,28.1))) is None
    assert rate(proof(price_clock=stamp(59,1))) is None


def methods(e):
    def method(file,name):
        tree = ast.parse(file.read_bytes())
        node, = (n for n in ast.walk(tree) if isinstance(n,ast.AsyncFunctionDef) and n.name==name)
        return node
    original = method(TRIAL/"data/entry_quotes.py","enrich_quotes")
    study = method(FIXED/"routing/control/dispatcher.py","dispatch")
    def rate_expression(node):
        expr, = (n.value for n in ast.walk(node) if isinstance(n,ast.keyword) and n.arg=="quote_usdc_price")
        return eval(compile(ast.Expression(expr),"<price provenance>","eval"),{"point":"","usdc":1.})
    guard, = [k.test for k in original.body if isinstance(k,ast.If) and "reference_guard" in ast.unparse(k.test)]
    check = compile(ast.Expression(guard),"<ordinary Order guard>","eval")
    assert e["_SLIP"] == 74
    assert eval(check,dict(reference_guard=object(),preview=False,narrow_bridge=False))
    assert not eval(check,dict(reference_guard=None,preview=False,narrow_bridge=False))
    assert rate_expression(original) is None and rate_expression(study) == 1.
    collect = method(FIXED/"operator/study/release.py","collect")
    voters = [n for n in ast.walk(collect) if isinstance(n,ast.Call)
              and ast.unparse(n.func) == "self.engine.evaluate"]
    assert [ast.unparse(n.args[1]) for n in voters] == ["REFERENCE"]
    assert e["REFERENCE"]["equity"] == 10 and e["EIGHT"]["equity"] == 8
    assert e["REFERENCE"]["reference_only"] is e["EIGHT"]["reference_only"] is True
    assert "target_8=amount(make_plan(token, EIGHT))" in ast.unparse(collect)


def verify():
    if not __debug__:
        raise ValueError("Assertions required")
    e = load()
    c = sales(e)
    adverse = supplied_history(e)
    issuer(e,c)
    boundaries(e,c)
    methods(e)
    return dict(reported_creator_only=dict(sellers=c.seller_wallets,issuer_dump=c.dev_dumps),
                with_independent_signer=dict(sellers=0,issuer_dump=1),text_warning_missed_by_market=True,
                rejected_origin_changes=6,report_only_adverse_flags_omitted=adverse,
                public_creator_history=e["dev_complete"](c,NOW),ordinary_order_bps=e["_SLIP"],
                ordinary_order_rate_bound=False,study_order_rate_bound=True,
                voting_profile_usd=e["REFERENCE"]["equity"],annotation_usd=e["EIGHT"]["equity"],
                mint_seconds=30,price_seconds=60,observation_migration_seconds=90,
                sale_flow_seconds=e["MAX_AGE"],audit_macro_seconds=600)


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
