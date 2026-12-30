"""Use only isolated staged voter modules with artificial inputs. Never import release.py."""
import ast
import asyncio
from dataclasses import replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import sys

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
STAGE = FIXED/"operator/trial02"
SOURCE = FIXED/"operator/study/release.py"
RELEASE = "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"
MANIFEST = "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"
assert sha256(SOURCE.read_bytes()).hexdigest() == RELEASE
assert sha256(STAGE.with_suffix(".json").read_bytes()).hexdigest() == MANIFEST
FILES=json.loads(STAGE.with_suffix(".json").read_bytes())
ALLOWED = ("agents/__init__.py","agents/common.py","agents/market.py","agents/proof.py",
           "agents/registry.py","agents/risk.py","agents/strength.py","agents/trade.py",
           "core/__init__.py","core/limits.py","core/models.py","core/voting_engine.py")
for f in ALLOWED + ("live/tokens.py","live/admission.py","core/opportunities.py","core/pipeline.py"):
    assert sha256((STAGE/f).read_bytes()).hexdigest()==FILES[f], f
sys.path.insert(0, str(STAGE))
try:
    from agents.registry import VOTERS
    from agents.common import Context, number, fresh
    from agents.market import entry_signal, ENTRY_READY
    from agents.proof import quote_problem, recent_sale, migration_problem, route_risk
    from agents.risk import rug_issues
    from agents.trade import plan_and_limits, estimated_round_trip_ok
    from core.models import Candidate, AGENTS, VETOES, APPROVALS
    from core.voting_engine import VotingEngine
finally:
    sys.path.pop(0)
for f in ALLOWED:
    mod=f.removesuffix(".py").removesuffix("/__init__").replace("/",".")
    assert Path(sys.modules[mod].__file__).resolve()==STAGE/f
assert tuple(VOTERS)==tuple(AGENTS) and len(AGENTS)==12 and APPROVALS==10


def literals(path, keys):
    """Only read the named constant assignments. No executable module imports."""
    data={}
    for node in ast.parse(path.read_text(encoding="utf8")).body:
        if not isinstance(node,ast.Assign) or ast.unparse(node.targets[0]) not in keys: continue
        name=ast.unparse(node.targets[0])
        expr=node.value
        if isinstance(expr,ast.Call):
            assert ast.unparse(expr.func)=="dict"
            assert [ast.unparse(x) for x in expr.args]==([] if name=="REFERENCE" else ["REFERENCE"])
            data[name]=dict({} if not expr.args else data["REFERENCE"],
                            **{x.arg:ast.literal_eval(x.value) for x in expr.keywords})
        else:
            data[name]=ast.literal_eval(expr)
    assert data.keys()==set(keys)
    return data


BOOKS=literals(SOURCE,("REFERENCE","EIGHT"))
PUBLIC=literals(STAGE/"live/tokens.py",("USDC","TOKEN_2022"))
REFERENCE=BOOKS["REFERENCE"]
NOW=1000.0
assert REFERENCE["cash"]==REFERENCE["equity"]==10 and REFERENCE["reference_only"] is True
assert all(REFERENCE[k] is False for k in ("connected","armed","authorized","pending","funded"))


def pure(name,path,items):
    """Isolate one pure expression from pinned source. No parent module executes."""
    tree=ast.parse(path.read_text(encoding="utf8"))
    func,=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name==name]
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom)) for n in ast.walk(func))
    ns=dict(items)
    exec(compile(ast.Module(body=[func],type_ignores=[]),str(path),"exec"),ns)
    return ns[name]


precondition=pure("market",SOURCE,dict(rug_issues=rug_issues,migration_problem=migration_problem,
    recent_sale=recent_sale,safety=SimpleNamespace(number=number,fresh=fresh)))
clock_trigger=pure("trigger",STAGE/"core/opportunities.py",dict(entry_signal=entry_signal, Candidate=Candidate))
assert VETOES=={"MACRO_CHIEF","RUG_GUARD"}


def require(test, reason):
    if not test:
        raise ValueError(reason)


within_band=pure("validate_route_price",STAGE/"live/admission.py",
    dict(D=Decimal,localcontext=localcontext,number=number,Intent=SimpleNamespace,require=require))


def candidate():
    # Labels on a made-up public candidate for the pure ballot boundary only.
    # Neither the strings nor the proof fields represent a pool or a real attestation.
    return Candidate(mint="artificial-asset",symbol="TEST",pair="artificial-pool",
        source="live",price=1.,observed_at=990.,age_minutes=30.,liquidity_usd=75_000.,
        volume_5m=2000.,buys_5m=15,sells_5m=10,change_5m=2.,closes=(.97,.98,1.),
        dex_id="pumpswap",quote_mint=PUBLIC["USDC"],mint_decimals=6,
        token_program=PUBLIC["TOKEN_2022"],mint_check="verified · restricted routes",
        contract_safe=True,mint_disabled=True,freeze_disabled=True,lp_locked_pct=100.,
        top10_pct=25.,largest_pct=4.,audit_at=991.,creator="artificial-issuer",
        migration_verified=True,migration_source="Solana finalized · PumpSwap",migration_at=992.,
        migration_pool="artificial-pool",migration_mint="artificial-asset",
        btc_change_pct=0.,sol_change_pct=0.,volatility_pct=5.,macro_at=993.,
        sale_at=988.,flow_at=994.,seller_wallets=3)


def priced(c, short=0):
    # Same 75 bp Build arithmetic from the prior agreed $1 example.
    # Verify entered and reverse units, both minima and 3% common mark limits.
    assert short in (0,1)
    for i,(raw,out,floor) in enumerate(((750000,750000,744375),(744375,758186-short,752500-short))):
        assert (out*9925+9999)//10000==floor
        assert raw*97 <= floor*100 <= out*100 <= raw*103
        within_band(SimpleNamespace(raw=raw,buy=i==0,price=c.price),c.mint_decimals,
                    floor,out,c.price,usdc=1.,checking_exit=i==1)
    return replace(c,entry_quote_raw=750000,tokens_quote_raw=744375,return_quote_raw=752500-short,
        impact_pct=0.,quote_at=996.,exit_quote_at=998.,quote_usdc_price=1.,
        quote_pool=c.pair,quote_mint_in_scope=c.mint,quote_status="verified",quote_full=True)


def enriched(c):
    # Only for the ordinary full-input control, never present on the study tape.
    return replace(c,dev_rugs=0,dev_dumps=0,dev_prior_launches=2,dev_at=991.,
        whale_wallets=3,whale_net_usd=1000.,whale_dominance_pct=36.,flow_wallets=20,
        volume_windows=5,volume_median_5m=1000.,buy_share_pct=60.,wash_pct=5.,
        x_at=991.,x_mentions=25,x_independent=12,x_velocity_pct=30.,x_bot_pct=2.,
        tg_at=991.,tg_mentions=25,tg_independent=12,tg_velocity_pct=30.,tg_bot_pct=2.,
        tg_forwarded=0,tg_x_copies=0)


async def cast(c, *, reference=True, mark=False):
    # Unset the reference-only branch for a disconnected comparison only.
    # Never construct a non-reference tally, order, client or authorization.
    book=dict(REFERENCE,reference_only=reference)
    if mark:
        assert not reference
        book["sol_price"]=60.
    assert all(book[k] is False for k in ("connected","armed","authorized","pending","funded"))
    plan,limits=plan_and_limits(c,book)
    ctx=Context(c,plan,NOW,book["equity"],book["cash"],0,reference_only=reference,limits=limits)
    votes=tuple([await VOTERS[k](ctx) for k in AGENTS])
    assert tuple(v["agent"] for v in votes)==AGENTS
    names=[v["agent"] for v in votes if v["vote"]=="YES"]
    if reference:
        decision,official=await VotingEngine().evaluate(c,book,NOW)
        assert official==plan and not decision.faults and not decision.approved and decision.votes==votes
    return dict(yes_count=len(names),yes=names,reference_only=reference,chart=clock_trigger(c),
                proof_at_voter_input=precondition(c,NOW),amount_raw=round(plan.amount*1e6),
                gas_micro=round(plan.gas_usd*1e6),quote_ok=not quote_problem(c,plan,NOW),
                route_risk_ok=not route_risk(c,plan,NOW),
                planning_estimate_ok=estimated_round_trip_ok(plan,min_entry=limits.min_entry,
                                                            max_entry=limits.max_entry))


async def run():
    base=candidate()
    c=priced(base)
    full=enriched(c)
    repeat=Candidate(mint=c.mint,pair=c.pair,symbol="TEST",source="live",
                     price=1.,observed_at=990.,closes=c.closes,change_5m=2.,liquidity_usd=75_000.,
                     buys_5m=15,sells_5m=10,volume_5m=2000.,dex_id="pumpswap",quote_mint=c.quote_mint)
    cases={"study":await cast(c),
           "first_no_chart":await cast(replace(c,closes=(1.,))),
           "flat_chart":await cast(replace(c,closes=(1.,1.,1.),change_5m=0.)),
           "no_quote":await cast(base),
           "one_unit_short":await cast(priced(base,short=1)),
           "repeat":await cast(repeat),
           "ordinary_reference":await cast(full),
           "direct_same_fees":await cast(c,reference=False),
           "direct_synthetic_mark":await cast(c,reference=False,mark=True),
           "direct_full_inputs":await cast(full,reference=False,mark=True)}
    expected={"study":4,"first_no_chart":4,"flat_chart":4,"no_quote":2,"one_unit_short":3,
              "repeat":0,"ordinary_reference":9,"direct_same_fees":6,
              "direct_synthetic_mark":7,"direct_full_inputs":12}
    assert {k:v["yes_count"] for k,v in cases.items()}==expected,cases
    assert set(cases["study"]["yes"])=={"RUG_GUARD","MACRO_CHIEF","MIGRATION","LIQUIDITY_WARDEN"}
    assert cases["study"]["chart"]==cases["repeat"]["chart"]==ENTRY_READY
    assert cases["flat_chart"]["chart"]!=ENTRY_READY and cases["first_no_chart"]["chart"]!=ENTRY_READY
    assert set(cases["one_unit_short"]["yes"])==set(cases["study"]["yes"])-{"MACRO_CHIEF"}
    assert set(cases["no_quote"]["yes"])=={"RUG_GUARD","MIGRATION"}
    assert set(cases["direct_synthetic_mark"]["yes"])-set(cases["direct_same_fees"]["yes"])=={"EXIT_MANAGER"}
    assert all(row["amount_raw"]==750000 for name,row in cases.items() if name!="repeat")
    assert plan_and_limits(c,BOOKS["EIGHT"])[0].amount==.60
    return dict(release=RELEASE, source_manifest=MANIFEST, synthetic_only=True,
                counts=cases,study_size_only_raw=600000,actual_evidence=0)


def check():
    return asyncio.run(run())
