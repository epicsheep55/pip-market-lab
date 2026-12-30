"""Independent trial02-only schedule check. No application imports, client, saved rows or I/O writes."""
from __future__ import annotations
import ast
from dataclasses import asdict, dataclass, replace
from decimal import Decimal, localcontext
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[2] / "operator/trial02"
T = 60000


def verify(value, why):
    if not value:
        raise ValueError(why)


def parse(relative):
    return ast.parse((ROOT / relative).read_text(encoding="utf-8-sig"))


def fragment(nodes):
    part = ast.Module(nodes, [])
    verify(not any(isinstance(n, (ast.Import, ast.ImportFrom, ast.Await)) for n in ast.walk(part)),
           "unexpected dependency")
    return compile(part, "<trial02 isolated>", "exec")


def prepare():
    # Synthetic structural checks, prices and clocks. Entry, execution and voter merit are out of scope.
    env = dict(__name__="__main__", dataclass=dataclass, Decimal=Decimal, localcontext=localcontext,
               time=NS(time=lambda: T), asyncio=NS(Event=object, get_running_loop=lambda: NS(time=lambda: 0)),
               USDC="unit", WSOL="wrapped", SKIP=set(), SIGNER_LIMITS=set(), mint_address=bool,
               ENTRY_READY="ready", entry_signal=lambda _: ("ready",), fee_room=lambda *_: False,
               canonical_pump_address=lambda _: True, _lower_cost_pump=lambda *_: False)
    def pick(path, words):
        mapping = {}
        for node in parse(path).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                mapping[node.name] = node
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                mapping[node.targets[0].id] = node
        exec(fragment([mapping[k] for k in words.split()]), env)

    pick("core/models.py", "ROLE_NAMES AGENTS APPROVALS MAX_AGE Candidate")
    pick("agents/common.py", "number fresh")
    pick("agents/proof.py", "count")
    pick("agents/market.py", "turnover_multiple")
    pick("agents/risk.py", "MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues")
    pick("agents/strength.py", "MARKET ORIGINAL REQUIRED")
    pick("data/review_memory.py", "LOOKBACK HARD_SECONDS SOFT_SECONDS CREATOR_SECONDS OFF_BAND_SECONDS "
         "ROUTE_SECONDS _HOLD _CHART_NO _WEAK _same_market _outside_band directional_counts measured_surge "
         "_flow_shortfall _weak_creator LastReview _repeat_issue _reason remember")
    pick("data/feeds.py", "_count _rank _watch_snapshot _active_total _active_pool _entry_hint "
         "_directional _flow_lead _warming_lead _flow_tier _flow_size _trade_room _cost_hint "
         "_rotate _shortlist rotate_weak_lead rotate_warned_lead _inspection_order _RugBatch")
    pick("core/pipeline.py", "market_session")
    cycle, = [n for n in ast.walk(parse("core/pipeline.py"))
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "live_cycle"]
    flags = [n for n in ast.walk(cycle) if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in
             {"feeds.funded_search", "feeds.issuer_warnings", "feeds.migration_priority"}]
    verify(len(flags) == 3, "scan flags")
    scan, = [n for n in ast.walk(parse("data/feeds.py"))
             if isinstance(n, ast.AsyncFunctionDef) and n.name == "scan"]
    first, = [i for i, n in enumerate(scan.body) if ast.unparse(n).startswith("remaining, rotated = ")
              or ast.unparse(n).startswith("(remaining, rotated) = ")]
    last, = [i for i, n in enumerate(scan.body) if ast.unparse(n).startswith("self._reviewed_identity = ")]
    expiry, = [n for n in scan.body if isinstance(n, ast.Assign)
               and ast.unparse(n.targets[0]) == "batch.candidates"]
    return env, fragment(sorted(flags, key=lambda n: n.lineno)), fragment(scan.body[first:last]), fragment([expiry])


def check():
    env, flags, selection, expire = prepare()
    pools = [env["Candidate"](mint=f"option-{i}", pair=f"venue-{i}", symbol="FIXTURE", price=2,
             observed_at=T-4, age_minutes=300+i, liquidity_usd=95000, volume_5m=5100-i*300,
             volume_1h=36000, volume_windows=5, volume_median_5m=2000, buys_5m=32,
             sells_5m=18, change_5m=6, quote_mint="unit", dex_id="pumpswap") for i in range(4)]
    verify(all(env["_entry_hint"](c, T) and env["_flow_lead"](c, T) for c in pools), "four viable leads")
    def history(number, *, market=False, reference=True, issue=""):
        h = {}
        for at in (T-70, T-35):
            for c in pools[:number]:
                e = asdict(replace(c, observed_at=at-4))
                yes = {"POSITION_SIZER"}
                if issue:
                    e["notes"] = ["RugCheck: " + issue]
                else:
                    yes.add("RUG_GUARD")
                    e.update(audit_at=at, contract_safe=True, mint_disabled=True, freeze_disabled=True,
                             largest_pct=6, top10_pct=27, lp_locked_pct=100, creator="fixture",
                             flow_at=at, sale_at=at-3, seller_wallets=1)
                row = dict(roster=env["MARKET" if market else "ORIGINAL"], source="live", event="skip",
                           mint=c.mint, at=at, evidence=e, entered=False, approved=False, faults=[],
                           reference_only=reference, yes=len(yes),
                           vetoes=[a for a in ("RUG_GUARD", "MACRO_CHIEF") if a not in yes],
                           votes=[dict(agent=a, vote="YES" if a in yes else "NO") for a in env["AGENTS"]])
                env["remember"](h, row, at)
        return h
    original = history(1)
    verify(len(original) == len(history(1, reference=False)) == 1, "original-roster write")
    verify(not history(1, market=True, reference=False), "market write")
    verify(not history(1, issue="ConnectTimeout") and len(history(1, issue="HTTP 429")) == 1,
           "recognized timeout vs other unavailable reports")
    verify(next(iter(original.values())).penalty(pools[0], T) == 1, "active repeat")

    def scan(h, *, funded=False, market=False, ready=False, pending=False, retry=False):
        view = dict(entry_strategy=env["MARKET" if market else "ORIGINAL"], armed=funded,
                    authorized=funded, funded=funded, positions=[], pending=pending)
        lead = pools[0]
        pipeline = NS(mode="live", watching=True, warning_ready=ready, status={"scans": []},
                      issuer_warnings=frozenset({lead.mint}))
        feed = NS(prior_reviews=h, search_sol_price=None, cursor=30,
                  reviewed={lead.mint: 29})
        exec(flags, dict(env, self=pipeline, view=view, feeds=feed))
        scope = dict(env, self=feed, full=pools, funded_search=feed.funded_search, limit=3,
                     retries=((lead.mint, lead.pair),) if retry else ())
        exec(selection, scope)
        return len(scope["remaining"]), len(scope["ranked"]), scope["rotated"], lead in scope["ranked"]

    verify(scan({}) == (4, 3, 0, True), "capacity only")
    verify(scan(original) == (3, 3, 1, False), "reference penalty")
    verify(scan(original, funded=True) == (3, 3, 1, False), "funded original penalty")
    verify(scan(original, funded=True, market=True) == (3, 3, 1, False), "inherited penalty")
    verify(scan(history(3)) == (1, 1, 3, False), "unfilled slots")
    verify(scan({}, funded=True, ready=True) == (4, 3, 0, True), "ordinary search")
    verify(scan({}, funded=True, market=True, ready=True) == (4, 3, 1, False), "warning swap")
    verify(scan({}, funded=True, market=True, ready=True, pending=True) == (4, 3, 0, True), "pending")
    verify(scan(original, funded=True, market=True, ready=True, retry=True) == (4, 3, 0, True),
           "exact retry")

    # Same three selected markets. A change in read order changes retry priority.
    trio = [replace(c, dex_id="raydium" if i < 2 else "pumpswap") for i, c in enumerate(pools[:3])]
    order = env["_inspection_order"](trio, T)
    verify(order == [0, 2, 1], "funded inspection priority")
    protected = env["_inspection_order"](trio, T, rechecks=((trio[1].mint, trio[1].pair),))
    verify(protected == [0, 1, 2], "protected inspection order")
    group = env["_RugBatch"](trio, order, 30)
    verify(group.deadline == 5, "healthy retry budget")
    trio[0] = replace(trio[0], observed_at=T-119)
    group = env["_RugBatch"](trio, order, 30)
    verify(group.deadline == 0, "oldest market blocks retry budget")
    batch = NS()
    exec(expire, dict(env, batch=batch, self=NS(context=NS(apply=lambda c: c)), inspected=trio, now=T+2))
    verify(len(batch.candidates) == 2, "post-inspection loss")
    return dict(viable=4, capacity=3, selected_no_penalty=3, selected_three_penalties=1,
                selected_warning_swap=3, selected_before_expiry=3, retained_after_expiry=2,
                retry_budget_seconds=[5, 0], fresh_sales=0)


if __name__ == "__main__":
    print(check())
