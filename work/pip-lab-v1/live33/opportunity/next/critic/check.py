"""Synthetic timeout and recovery on isolated current, staged and saved decision code."""
from __future__ import annotations
import ast
import hashlib
from pathlib import Path
import re
import runpy
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
CURRENT = LAB.parents[1] / "outputs/crypto_consensus"
STAGED = LAB / "live33/operator/staged"
R5 = HERE.parents[1] / "critic/round5/check.py"
R2 = HERE.parents[1] / "critic/round2/check.py"
INITIAL = "81d71ac332095f3f5c6bca53f4dc4f338579575dfdda54c1cb4ae7d5ca583cb5"
BASE_HASH = "ce815c196977890c54b1d2a4978c81c3468b4f6aaf3ca8eb72e8148f7d304359"
NOW = 10_000
FAIL = "Quote skipped after a failed safety check"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def source(root, path):
    return (Path(root) / path).read_text(encoding="utf-8-sig")


def extract(ops, text, names, cls=None):
    nodes = ast.parse(text).body
    if cls:
        owner, = [n for n in nodes if isinstance(n, ast.ClassDef) and n.name == cls]
        nodes = owner.body
    def key(n):
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            return n.targets[0].id
        return getattr(n, "name", "")
    selected = [n for n in nodes if key(n) in names.split()]
    require(len(selected) == len(names.split()), names)
    part = ast.Module(selected, [])
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(part)), "import")
    exec(compile(part, "<pure test fragment>", "exec"), ops)


def finish(job):
    try:
        job.send(None)
    except StopIteration as done:
        return done.value
    job.close()
    raise ValueError("unexpected suspension")


async def gather(*tasks):
    return [await task for task in tasks]


class Context:
    async def __aenter__(self):
        return None
    async def __aexit__(self, *args):
        return False


def load(root, review_source=None):
    base = runpy.run_path(str(R5))
    base["fragments"].__globals__["ROOT"] = Path(root)
    base["SYNTHETIC"]["load"].__globals__["ROOT"] = Path(root)
    ops, block = base["fragments"]()
    ops.update(sample=base["sample"], re=re, SIGNER_LIMITS=frozenset(), MAX_SLIPPAGE_PCT=1.0,
               replace=lambda c, **k: Box(**(vars(c) | k)), RUG="synthetic", _map=lambda v: v or {},
               asyncio=Box(gather=gather, timeout=lambda *_: Context()), prefetch_tape=lambda *_: Context(),
               trigger=lambda _: "ready", migration_problem=lambda *_: "", dev_complete=lambda *_: False,
               volume_complete=lambda *_: False, accumulation_signal=lambda *_: False,
               preview_market=lambda *_: True, make_plan=lambda *_: Box(amount=0.5),
               clear_quote=lambda c, reason: Box(**(vars(c) | {"quote_status": reason})))
    memory = source(root, "data/review_memory.py")
    extract(ops, memory, "_CHART_NO _CREATOR_ISSUES _UNSUPPORTED _IMPACT _BRIDGE_IMPACT")
    extract(ops, review_source or memory, "_reason _repeat_issue _flow_shortfall remember")
    extract(ops, source(root, "agents/strength.py"), "REQUIRED")
    extract(ops, source(root, "agents/proof.py"), "recent_sale")
    extract(ops, source(root, "data/feeds.py"), "_inspect", "MarketFeeds")
    extract(ops, source(root, "data/market_checks.py"), "screen")
    extract(ops, source(root, "core/opportunities.py"), "quote_order")
    pipeline = source(root, "core/pipeline.py")
    extract(ops, pipeline, "market_session deferred_quotes CHART_DEFERRED")
    reader = runpy.run_path(str(R2))["load"]
    reader.__globals__["SOURCE"] = Path(root) / "core/pipeline.py"
    exec(reader(), ops)
    return ops, block


def observed(ops, index, at, *, failure=True, surge=False):
    c = ops["sample"](index, surge=surge)
    vars(c).update(observed_at=at - 5, audit_at=None, mint_disabled=None, freeze_disabled=None,
                   contract_safe=None, largest_pct=None, top10_pct=None, lp_locked_pct=None,
                   creator="", dev_rugs=None, dev_dumps=None, dev_status="", notes=(),
                   migration_verified=None, sale_at=None, flow_at=None, seller_wallets=None,
                   quote_status=FAIL, quote_full=False)
    if failure:
        vars(c).update(notes=("RugCheck: ConnectTimeout",))
    else:
        vars(c).update(audit_at=at, mint_disabled=True, freeze_disabled=True, contract_safe=True,
                       largest_pct=5, top10_pct=20, lp_locked_pct=100, creator="synthetic",
                       seller_wallets=1, sale_at=at-2, flow_at=at, migration_verified=True,
                       dev_rugs=0, dev_dumps=0, quote_status="")
    return c


def record(ops, c, at, *, market=False, yes=("POSITION_SIZER",)):
    return dict(roster=ops["MARKET" if market else "ORIGINAL"], source="live", at=at, mint=c.mint,
                evidence=vars(c).copy(), approved=False, entered=False, event="skip", faults=[],
                reference_only=not market, vetoes=["RUG_GUARD", "MACRO_CHIEF"], yes=len(yes),
                quote_status=c.quote_status, votes=[dict(agent=k, vote="YES" if k in yes else "NO")
                                                    for k in ops["AGENTS"]])


def batch(ops, *, market=False, failure=True, warned=False):
    events = []
    async def fetch(*_):
        events.append("inspection")
        return None, None, "ConnectTimeout"
    async def enrich(_, c, *_rest):
        return c
    async def verify(_, candidates):
        return candidates, "synthetic", 400
    async def marks(_, keys):
        events.append("marks")
        return {k: (1.0, 400) for k in [*keys, ops["USDC"], ops["WSOL"]]}
    async def read(_, token, *_rest, **kwargs):
        events.append("reader")
        return token
    ops.update(enrich=enrich, verify_mints=verify, usd_quotes=marks, enrich_quotes=read)
    tokens = [observed(ops, i, NOW, failure=failure, surge=True) for i in range(3)]
    if failure:
        for c in tokens:
            c.notes = ()
        # The staged client may retry internally. Compare final unavailable
        # reports only, with no effect from the number of underlying requests.
        scanner = Box(client=object(), _fetch=fetch, _risk_report=fetch)
        tokens = [finish(ops["_inspect"](scanner, c)) for c in tokens]
        require(all(c.notes == ("RugCheck: ConnectTimeout",) and c.audit_at is None for c in tokens),
                "risk timeout")
    tokens, labels = finish(ops["screen"](object(), tokens, 1, market, True))
    expected = "wallet session · execution uses /build" if market else "5/5 USD marks"
    require(labels["Jupiter"] == expected and events.count("marks") == int(not market), "mark path")
    book = dict(entry_strategy=ops["MARKET" if market else "ORIGINAL"], mode="live", authorized=market,
                connected=True, armed=market, funded=market, reference_only=not market,
                pending=False, positions=[], stale=False)
    require(ops["market_session"](book) == market, "roster")
    deferred = set() if market else ops["deferred_quotes"](tokens, book, 1, NOW)
    warnings = frozenset({tokens[0].mint}) if warned else frozenset()
    indices = ops["quote_order"](tokens, deferred, NOW, market=market, issuer_warnings=warnings)
    routed = [finish(ops["_routes"](Box(mode="live"), object(), tokens[i], book,
                                   defer=i in deferred)) for i in indices]
    require(sorted(indices) == [0, 1, 2] and not any(map(ops["warning"], tokens)), "scheduling")
    require(indices == ([1, 2, 0] if warned and market and not failure else [0, 1, 2]), "priority")
    require(events.count("reader") == (0 if failure else 3), "handoffs")
    require(all((c.quote_status == FAIL) == failure for c in routed), "first reason")
    return events.count("reader")


def exercise(ops):
    for market in (False, True):
        for warned in (False, True):
            for failure in (True, False):
                batch(ops, market=market, warned=warned, failure=failure)
    def memory(*, market=False, same=False):
        history, penalties = {}, []
        for at in (NOW - 90, NOW - 45):
            for i in range(3):
                c = observed(ops, i, at)
                if same:
                    c.observed_at = NOW - 95
                ops["remember"](history, record(ops, c, at, market=market), NOW)
            penalties.append(sum(item.repeated for item in history.values()))
        return history, penalties
    original, penalties = memory()
    require(memory(market=True) == ({}, [0, 0]), "market roster memory")
    require(memory(same=True)[1] == [0, 0], "same timestamp")
    require(not any(item.flow_shortfall for item in original.values()), "false shortfall")
    lengths = []
    for n in (3, 4, 6):
        pool = [observed(ops, i, NOW, failure=False, surge=True) for i in range(n)]
        kept, delayed = ops["_rotate"](pool, 3, original, (), NOW, funded_search=False)
        require(all(not ops["rug_issues"](c, NOW) and ops["_flow_lead"](c, NOW) for c in pool), "recovery")
        lengths.append([len(kept), delayed])
    return dict(repeated=penalties, recovered_before_shortlist=lengths, timeout_handoffs=0,
                clean_handoffs_without_competition=3, automatic_issuer_warnings=0)


def check():
    initial = (HERE / "Original.txt").read_bytes()
    require(hashlib.sha256(initial).hexdigest() == INITIAL, "original fragments changed")
    expected = dict(repeated=[0, 3], recovered_before_shortlist=[[3, 0], [1, 3], [3, 3]],
                    timeout_handoffs=0, clean_handoffs_without_competition=3, automatic_issuer_warnings=0)
    require(exercise(load(CURRENT, initial.decode())[0]) == expected, "original counterexample")
    frozen = (HERE.parent / "baseline/data/review_memory.py").read_bytes()
    require(hashlib.sha256(frozen).hexdigest() == BASE_HASH, "baseline snapshot")
    for root in (CURRENT, STAGED):
        raw = (root / "data/review_memory.py").read_bytes()
        original = raw if hashlib.sha256(raw).hexdigest() == BASE_HASH else frozen
        result = exercise(load(root, original.decode("utf-8-sig"))[0])
        require(result == expected, ("baseline changed", result))
    return expected


if __name__ == "__main__":
    print(check())
