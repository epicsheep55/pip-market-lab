"""Static dependency assertions only. No staged module is imported or executed."""
import ast
from hashlib import sha256
import json
from pathlib import Path


PINS = {
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "core/opportunities.py": "329f5691d1b8a37df569159b10a942caca8b9a36b1f7e029254c50f86dbbc622",
    "data/market_checks.py": "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b",
    "data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
    "agents/trade.py": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "core/voting_engine.py": "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "agents/registry.py": "a5b8273ffcaf78b432b5ae35d4a5339fe384fa2002354c7e9dfc032355f54b59",
    "agents/risk.py": "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "agents/strength.py": "47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036",
}


def check():
    folder = Path(__file__).resolve().parents[3] / "steps/screen/strict"
    sources = {}
    for path, pin in PINS.items():
        raw = (folder / path).read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError("Source differs from reviewed copy: " + path)
        sources[path] = ast.parse(raw)

    def section(path, name):
        node, = (f for f in ast.walk(sources[path])
                 if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == name)
        return ast.unparse(node)

    def ordered(text, *terms):
        offset = 0
        for term in terms:
            assert term in text[offset:], term
            offset = text.index(term, offset) + len(term)

    pipeline = "core/pipeline.py"
    cycle = section(pipeline, "live_cycle")
    ordered(cycle, "feeds.funded_search", "not any((r.get('approved')",
            "await feeds.scan(", "await asyncio.gather(collect_market()",
            "await screen(", "get('authorized')), True)", "await self.process(")
    screen = section("data/market_checks.py", "screen")
    ordered(screen, "plan_quotes=False", "verify_mints(client, candidates), prices()",
            "not plan_quotes", "await round_trip(")
    ordered(section(pipeline, "_complete"), "cross_check(", "enrich_migration(",
            "await asyncio.gather(audit(), migration())")
    process = section(pipeline, "process")
    ordered(process, "self._complete(", "self.account.voting_snapshot()",
            "deferred = set() if market else deferred_quotes(", "quote_order(",
            "await asyncio.gather(*(self._routes(", "tokens[i] = token", "await x_slot(",
            "await self.engine.evaluate(", "ballots = await asyncio.gather(")
    priority = section("core/opportunities.py", "quote_order")
    assert "sorted(range(len(candidates)), key=priority, reverse=True)" in priority
    threshold = section(pipeline, "below_quote_threshold")
    assert "len(AGENTS) - sum(gaps) < APPROVALS" in threshold
    deferred = section(pipeline, "deferred_quotes")
    ordered(deferred, "book.get('armed') is not True or book.get('reference_only')",
            "return set()", "below_quote_threshold", "not preserve_probe(", "cycle % 5 == 0")
    chart = section(pipeline, "chart_blocks_entry")
    ordered(chart, "'SNIPER_EXEC' in REQUIRED", "market_session(book)", "book.get('armed') is True",
            "not book.get('reference_only')", "token.migration_verified is True", "trigger(token) != ENTRY_READY")
    assert "'SNIPER_EXEC'" in ast.unparse(sources["agents/strength.py"])
    routes = section(pipeline, "_routes")
    ordered(routes, "client is None", "rug_issues(", "token.migration_verified is False",
            "not recent_sale(", "book.get('halt_until')", "book.get('stale')", ">= 3",
            "chart_blocks_entry(", "elif defer:", "plan = make_plan(", "await enrich_quotes(")
    quotes = section("data/entry_quotes.py", "enrich_quotes")
    ordered(quotes, "clear_quote(", "await _leg(client, pace, c, USDC, c.mint, int(units)",
            "if impact > MAX_SLIPPAGE_PCT:", "await _leg(client, pace, c, c.mint, USDC, tokens",
            "quote_full=True")
    plan = section("agents/trade.py", "plan_and_limits")
    assert "c.btc_change_pct" in plan and "c.sol_change_pct" in plan
    for text in (priority, chart, threshold, deferred, routes, quotes, plan):
        assert all(term not in text for term in ("macro_chief", "MACRO_CHIEF", ".evaluate(", ".votes"))
    ordered(section("core/voting_engine.py", "evaluate"), "ctx = Context(",
            "self._cast(name, ctx) for name in AGENTS", "d = tally(")
    assert "'MACRO_CHIEF': macro_chief" in ast.unparse(sources["agents/registry.py"])
    ordered(section("agents/risk.py", "macro_chief"), "ctx.halted", "fresh(c.macro_at",
            "if ok:", "migration_problem(", "ctx.positions >= 3", "ctx.plan.amount > ctx.cash",
            "route_risk(c, ctx.plan, ctx.now)", "return vote('MACRO_CHIEF', ok")
    ordered(section("agents/proof.py", "route_risk"), "quote_problem(", "c.impact_pct >",
            "quoted_costs(", "net < debit")
    ordered(section("agents/proof.py", "quote_problem"), "c.quote_full is not True",
            "c.quote_pool != c.pair", "c.exit_quote_at", "c.tokens_quote_raw", "Quoted size changed")
    models = ast.unparse(sources["core/models.py"])
    assert "VETOES = frozenset({'RUG_GUARD', 'MACRO_CHIEF'})" in models and "APPROVALS = 10" in models
    assert "yes >= APPROVALS and (not vetoes)" in section("core/voting_engine.py", "tally")
    return dict(pinned_sources=len(PINS), static_only=True, prior_macro_yes_required=False,
                quotes_before_ballots=True, macro_yes_requires_route_check=True,
                order=["poll", "mint and optional marks", "audit and migration checks",
                       "schedule and check routes", "restore order", "evaluate current ballots"],
                chart_or_vote_ceiling_defers_reference_quote=False,
                chart_or_vote_ceiling_can_defer_active_quote=True,
                prior_approval_can_limit_optional_discovery=True, observations=0, requests=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
