"""Independent synthetic ceiling challenge. Import only the pinned, pure roster."""
import ast
import asyncio
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LAB = ROOT / "operator/trial02"
RELEASE = "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"
MANIFEST = "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"
READER = "1b50a53c86d5a6917e956d668767f9bb06ef2d6c4f45ac2b1b1f21843a6c0f8a"
DENIED = {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
NEEDS = {"dev_at": {"DEV_WATCHER"}, "x_at": {"X_SENTIMENT"}, "tg_at": {"TG_SCANNER"},
         "flow_wallets": {"WHALE_TRACKER", "VOLUME_ANALYST"}}
OTHERS = {"MIGRATION", "RUG_GUARD", "LIQUIDITY_WARDEN", "MACRO_CHIEF"}


def require(ok, why):
    if not ok:
        raise AssertionError(why)


def pinned(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, path.name)
    return data


def literal(tree, name):
    target, = [x.value for x in ast.walk(tree) if isinstance(x, ast.Assign)
               and len(x.targets) == 1 and ast.unparse(x.targets[0]) == name]
    if isinstance(target, ast.Call) and ast.unparse(target.func) == "dict" and not target.args:
        return {k.arg: ast.literal_eval(k.value) for k in target.keywords}
    return ast.literal_eval(target)


def audit_source():
    # Request code is parsed only. No application, runtime or adapter is loaded.
    rel = ast.parse(pinned(ROOT / "operator/study/release.py", RELEASE))
    book = literal(rel, "REFERENCE")
    require(book["reference_only"] is True and book["armed"] is False, "wrong view")
    votes, = [n for n in ast.walk(rel) if isinstance(n, ast.Call)
              and ast.unparse(n.func) == "self.engine.evaluate"]
    require(len(votes.args) == 3 and ast.unparse(votes.args[1]) == "REFERENCE"
            and not votes.keywords, "roster changed")
    sources = literal(rel, "SOURCES")
    pins, = [ast.literal_eval(n.comparators[0]) for n in ast.walk(rel) if isinstance(n, ast.Compare)
             and ast.unparse(n.left) == "PINS"]
    safety = ast.parse(pinned(ROOT / sources["safety"], pins["safety"]))
    discover = ast.parse(pinned(ROOT / sources["discover"], pins["discover"]))
    keep = literal(safety, "permitted")
    require(set(keep) == {"btc_change_pct", "sol_change_pct", "volatility_pct", "macro_at",
                          "flow_at", "sale_at", "seller_wallets"}, "observation whitelist")
    new, = [n for n in safety.body if isinstance(n, ast.FunctionDef) and n.name == "_new"]
    cleared = {k.arg for k in new.body[0].value.keywords if ast.unparse(k.value) == "None"}
    require({"dev_at", "dev_prior_launches", "flow_wallets", "whale_wallets",
             "whale_net_usd", "whale_dominance_pct", "wash_pct", "buy_share_pct"} <= cleared,
            "reset changed")
    rank, = [n for n in ast.walk(discover) if isinstance(n, ast.FunctionDef) and n.name == "rank"]
    returned = rank.body[-1].value.elt
    require(ast.unparse(returned.args[0]) == "quotes[ranked[i].mint]"
            and {k.arg for k in returned.keywords} == {"closes", "x_link", "tg_link"},
            "ranking-only history is no longer isolated")
    manifest = json.loads(pinned(LAB.with_suffix(".json"), MANIFEST))
    validator = ast.parse(pinned(ROOT / "dataset/binding/reader.py", READER))
    require(set(literal(validator, "_ABSENT_INPUTS")) == set().union(*NEEDS.values()),
            "absent-input roles differ")
    ballot, = [n for n in validator.body if isinstance(n, ast.FunctionDef) and n.name == "ballot"]
    blocked, = [c.iter for c in ast.walk(ballot) if isinstance(c, ast.comprehension)
                and isinstance(c.iter, ast.Tuple)]
    require(set(ast.literal_eval(blocked)) == DENIED, "reference role mapping")
    for fn in ("agents/__init__.py", "core/__init__.py", "agents/common.py", "agents/market.py",
               "agents/risk.py", "agents/registry.py", "agents/strength.py", "agents/proof.py",
               "agents/trade.py", "core/voting_engine.py", "core/models.py", "core/limits.py",
               "data/feeds.py", "data/public_links.py", "data/creator.py", "data/recheck.py"):
        pinned(LAB / fn, manifest[fn])
    return book, keep


async def _test(book, keep):
    from core.models import Candidate, AGENTS, APPROVALS
    from core.voting_engine import VotingEngine
    from agents.market import entry_signal, ENTRY_READY
    from agents.registry import VOTERS
    from agents.common import Context
    engine = VotingEngine()
    absent = set().union(*NEEDS.values())
    require(set(AGENTS) == set(VOTERS) == DENIED | absent | OTHERS and APPROVALS == 10, "roles")

    raw = Candidate(mint="synthetic", pair="testpool", symbol="TEST", dex_id="pumpswap",
                    observed_at=990, price=1., liquidity_usd=30000., age_minutes=20,
                    volume_5m=2000., volume_1h=10000., buys_5m=15, sells_5m=10,
                    change_5m=2., closes=(.98, .99, 1.))
    require(all(getattr(raw, k) is None for k in NEEDS), "hidden default")
    ready = replace(raw, audit_at=990, contract_safe=True, mint_disabled=True, freeze_disabled=True,
                    largest_pct=4., top10_pct=25., lp_locked_pct=100., creator="testcreator",
                    migration_verified=True, migration_at=990, migration_source="fixture",
                    migration_pool=raw.pair, migration_mint=raw.mint, mint_decimals=6)
    # Even an observation with extra favorable fields retains only the declared whitelist.
    extras = dict(whale_wallets=3, whale_net_usd=1000., whale_dominance_pct=35.,
                  flow_wallets=20, volume_windows=4, volume_median_5m=1000.,
                  buy_share_pct=60., wash_pct=5., dev_prior_launches=3,
                  dev_rugs=0, dev_dumps=0, dev_at=990,
                  x_at=990, x_mentions=20, x_independent=15, x_velocity_pct=30., x_bot_pct=3.,
                  tg_at=990, tg_mentions=20, tg_independent=15, tg_velocity_pct=30., tg_bot_pct=3.,
                  tg_forwarded=0, tg_x_copies=0)
    tape = replace(ready, **extras, macro_at=990, btc_change_pct=0., sol_change_pct=0.,
                   volatility_pct=5., seller_wallets=4, flow_at=990, sale_at=985)
    passed = replace(ready, **{key: getattr(tape, key) for key in keep})
    require(all(getattr(passed, k) is None for k in NEEDS), "leaking observations")
    priced = replace(passed, quote_full=True, quote_status="verified", quote_at=993,
                     exit_quote_at=999, quote_pool=raw.pair, quote_mint_in_scope=raw.mint,
                     quote_usdc_price=1., impact_pct=0., entry_quote_raw=500000,
                     tokens_quote_raw=511138, return_quote_raw=515000)

    async def attempt(candidate, expected):
        decision, plan = await engine.evaluate(candidate, book, 1000)
        ctx = Context(candidate, plan, 1000, 10., 10., 0, reference_only=True)
        direct = tuple([await VOTERS[name](ctx) for name in AGENTS])
        yes = {v["agent"] for v in direct if v["vote"] == "YES"}
        require(direct == decision.votes and not decision.faults and not decision.approved
                and decision.yes == len(yes) and yes == expected, (expected, decision))
        return dict(yes=sorted(yes), count=len(yes), chart=entry_signal(candidate)[0] == ENTRY_READY,
                    approved=decision.approved)

    cases = {
        "repeat_rising_chart": await attempt(raw, set()),
        "screened_no_route": await attempt(passed, {"RUG_GUARD", "MIGRATION"}),
        "complete_minima": await attempt(priced, OTHERS),
        "complete_no_chart": await attempt(replace(priced, closes=()), OTHERS),
        "inclusive_clocks": await attempt(replace(priced, audit_at=400, macro_at=400,
            migration_at=910, observed_at=880, sale_at=880, flow_at=880,
            quote_at=940, exit_quote_at=952), OTHERS),
        "volume_history_only": await attempt(replace(priced, volume_windows=4, volume_median_5m=1000.), OTHERS),
        "flow_count_only": await attempt(replace(priced, flow_wallets=20), OTHERS),
    }
    # Permissive controls *outside* the release. The actual standard voters
    # receive all other favorable evidence while one or more proofs are removed.
    rich = replace(priced, **extras)
    ablations = {}
    for count in range(5):
        for omitted in combinations(NEEDS, count):
            c = replace(rich, **dict.fromkeys(omitted))
            expected = (OTHERS | absent) - set().union(*(NEEDS[k] for k in omitted))
            a = await attempt(c, expected)
            ablations[",".join(omitted) or "none"] = a["count"]
    return dict(synthetic=True, release_sha256=RELEASE, manifest_sha256=MANIFEST, reader_sha256=READER,
                unavailable_inputs=sorted(absent), reference_no=sorted(DENIED),
                voter_input_cases=cases, outside_scope_missing_fields=ablations,
                required=APPROVALS, release_ceiling=4, unrestricted_reference_ceiling=9)


def check():
    book, keep = audit_source()
    prior = set(sys.modules)
    sys.path.insert(0, str(LAB))
    try:
        out = asyncio.run(_test(book, keep))
    finally:
        sys.path.pop(0)
    for name in ("agents", "agents.common", "agents.market", "agents.registry", "agents.strength",
                 "agents.risk", "agents.trade", "agents.proof", "core", "core.limits", "core.models",
                 "core.voting_engine"):
        require(Path(sys.modules[name].__file__).resolve().is_relative_to(LAB), "wrong roster module")
    require(not {s.split(".")[0] for s in set(sys.modules) - prior} &
            {"httpx", "requests", "data", "live", "solders"}, "unexpected import")
    return out


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
