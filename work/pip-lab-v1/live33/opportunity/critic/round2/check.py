"""PIP-466 first-reason regression. Execute just two AST definitions, with no real services."""
import ast
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as Box

SOURCE = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/core/pipeline.py"
TEXT = {
    "safety_or_migration_false": "Quote skipped after a failed safety check",
    "no_recent_sale": "Quote skipped · no verified recent independent sale",
    "account_unavailable_or_full": "Quote skipped · account is unavailable or full",
    "chart_deferred": "Quote deferred · required Sniper chart check failed",
    "indicative_route_unavailable": "Indicative route unavailable",
}
DEFERRED = ("Quote deferred · at least three independent checks cannot pass",
            "Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass")
NOW = 1000


def require(value, why):
    if not value:
        raise ValueError(why)


class BindStubs(ast.NodeTransformer):
    """The only internal imports in _routes are replaced by synthetic globals."""
    def visit_ImportFrom(self, node):
        names = [(n.name, n.asname) for n in node.names]
        require((node.module, names) in (("live.tokens", [("USDC", None)]),
                                        ("core.limits", [("limits_for", None)])), "unexpected import")
        return ast.copy_location(ast.Pass(), node)


def load():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8-sig"))
    chart, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "chart_blocks_entry"]
    cls, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Pipeline"]
    routes, = [n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_routes"]
    label, = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == "CHART_DEFERRED" for t in n.targets)]
    require(label == TEXT["chart_deferred"], "chart label changed")
    part = BindStubs().visit(ast.Module(body=[chart, routes], type_ignores=[]))
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(part)), "import")
    return compile(part, "<isolated route gates>", "exec")


def run_case(code, name, expected, *, client=True, live=True, bad=False, migration=True,
             age=0, sellers=1, chart=True, defer=False, unreachable=False, positions=0,
             stale=False, halted=False, market=True, fail="", reader=False):
    calls = []
    token = Box(source="live" if live else "other", migration_verified=migration,
                quote_mint="mock_quote", sale_at=NOW - age, flow_at=NOW)
    book = dict(mode="live", connected=True, armed=True, pending=False, authorized=market,
                funded=market, stale=stale, halt_until=halted, positions=[None] * positions)

    def plan(*_):
        calls.append("plan")
        if fail == "plan":
            raise ValueError("synthetic")
        return Box(amount=0.5)

    async def read(*_, **kwargs):
        calls.append("reader")
        if fail == "reader":
            raise ValueError("synthetic")
        return "quote_reader_handoff"

    def clear(_, reason):
        calls.append("clear")
        if reason == DEFERRED[int(unreachable)]:
            return "vote_ceiling_deferred"
        return next((k for k, v in TEXT.items() if v == reason), "unknown")

    env = dict(__builtins__={"len": len, "Exception": Exception, "dict": dict, "bool": bool}, Candidate=Box,
               CHART_DEFERRED=TEXT["chart_deferred"], REQUIRED={"SNIPER_EXEC"}, USDC="mock_quote",
               ENTRY_READY="ready", trigger=lambda _: "ready" if chart else "wait",
               market_session=lambda _: market, time=Box(time=lambda: NOW),
               rug_issues=lambda *_: bad, unreachable=lambda _: unreachable,
               recent_sale=lambda c, t: sellers >= 1 and 0 <= t - c.sale_at <= 120 and c.sale_at <= c.flow_at,
               make_plan=plan, enrich_quotes=read, clear_quote=clear, preview_market=lambda *_: True,
               fee_room=lambda *_: False)
    exec(code, env)
    job = env["_routes"](Box(mode="live"), object() if client else None, token, book, defer=defer)
    try:
        job.send(None)
    except StopIteration as done:
        actual = "no_client_or_nonlive" if done.value is token else done.value
    else:
        job.close()
        raise ValueError("unexpected I/O or suspension")
    sequence = (["plan", "reader"] if reader else ["plan"] if fail == "plan" else [])
    if expected not in ("no_client_or_nonlive", "quote_reader_handoff"):
        sequence.append("clear")
    require((actual, calls) == (expected, sequence), (name, actual, calls))
    return actual, int("reader" in calls)


def check():
    cases = [
        ("missing client first", "no_client_or_nonlive", dict(client=False, bad=True)),
        ("nonlive", "no_client_or_nonlive", dict(live=False)),
        ("safety before sale", "safety_or_migration_false", dict(bad=True, age=121, stale=True)),
        ("negative migration", "safety_or_migration_false", dict(migration=False, chart=False)),
        ("expired sale first", "no_recent_sale", dict(age=121, stale=True, chart=False)),
        ("no attributable seller", "no_recent_sale", dict(sellers=0)),
        ("stale", "account_unavailable_or_full", dict(stale=True, chart=False)),
        ("halted", "account_unavailable_or_full", dict(halted=True)),
        ("three positions", "account_unavailable_or_full", dict(positions=3, defer=True)),
        ("failed chart", "chart_deferred", dict(chart=False)),
        ("forced overlap", "chart_deferred", dict(chart=False, defer=True)),
        ("vote ceiling", "vote_ceiling_deferred", dict(market=False, defer=True, chart=False)),
        ("unreachable", "vote_ceiling_deferred", dict(market=False, defer=True, unreachable=True)),
        ("migration unknown", "quote_reader_handoff", dict(migration=None, chart=False, reader=True)),
        ("fresh boundary", "quote_reader_handoff", dict(age=120, reader=True)),
        ("position bypasses chart", "quote_reader_handoff", dict(positions=1, chart=False, reader=True)),
        ("plan failed", "indicative_route_unavailable", dict(fail="plan")),
        ("reader failed", "indicative_route_unavailable", dict(fail="reader", reader=True)),
    ]
    code = load()
    stages, reached = zip(*(run_case(code, name, label, **options) for name, label, options in cases))
    return {"synthetic": len(stages), "first_outcome": dict(Counter(stages)),
            "reader_calls": sum(reached), "http_requests": 0}


if __name__ == "__main__":
    print(check())
