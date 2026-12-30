"""PIP-338. Read source as syntax only. No application code is imported or run."""
import ast
from pathlib import Path
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
root = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"


def functions(path):
    source = (root / path).read_text("utf-8")
    return {n.name: n for n in ast.parse(source).body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def fields(call):
    return {k.arg: ast.unparse(k.value) for k in call.keywords}


def only(tree, kind, expression):
    item, = [n for n in ast.walk(tree) if isinstance(n, kind) and expression(n)]
    return item


def static_checks():
    quotes = functions("data/entry_quotes.py")
    proof = functions("agents/proof.py")
    clear = only(quotes["clear_quote"], ast.Return, lambda n: True).value
    reset = {k: "None" for k in ("quote_at", "exit_quote_at", "entry_quote_raw",
             "tokens_quote_raw", "return_quote_raw", "impact_pct", "quote_usdc_price")}
    reset.update(quote_pool="''", quote_mint_in_scope="''", quote_full="False", quote_status="reason")
    assert ast.unparse(clear.func) == "replace" and fields(clear) == reset
    outer = quotes["enrich_quotes"]
    start = only(outer, ast.Assign, lambda n: ast.unparse(n.targets[0]) == "empty")
    assert ast.unparse(start.value) == "clear_quote(c, '')"
    returns = [n for n in ast.walk(outer) if isinstance(n, ast.Return)]
    assert all(n.lineno > start.lineno and ast.unparse(n.value.func) == "replace"
               and ast.unparse(n.value.args[0]) == "empty" for n in returns)
    success, = [n for n in returns if "quote_full" in fields(n.value)]
    assert all(set(fields(n.value)) == {"quote_status"} for n in returns if n is not success)
    assert fields(success.value) == dict(quote_at="at", exit_quote_at="back_at",
        entry_quote_raw="int(units)", tokens_quote_raw="tokens", return_quote_raw="back",
        impact_pct="max(impact, reverse_impact)", quote_pool="c.pair",
        quote_mint_in_scope="c.mint", quote_status="'verified'", quote_full="True",
        quote_usdc_price="usdc if point else None")
    legs = sorted((n for n in ast.walk(outer) if isinstance(n, ast.Assign)
                   and ast.unparse(n.targets[0]) == "leg"), key=lambda n: n.lineno)
    assert [n.value.value for n in legs] == ["entry", "exit"]
    buy, sale = sorted((n for n in ast.walk(outer) if isinstance(n, ast.Await)), key=lambda n: n.lineno)
    assert all(ast.unparse(n.value.func) == "_leg" for n in (buy, sale))
    assert [ast.unparse(arg) for arg in buy.value.args[-3:]] == ["USDC", "c.mint", "int(units)"]
    assert [ast.unparse(arg) for arg in sale.value.args[-3:]] == ["c.mint", "USDC", "tokens"]
    assert fields(sale.value)["entry"] == "(at, impact)"
    cap = only(outer, ast.If, lambda n: ast.unparse(n.test) == "impact > MAX_SLIPPAGE_PCT")
    late = only(outer, ast.If, lambda n: ast.unparse(n.test) == "not at <= back_at <= now <= at + 12")
    assert legs[0].lineno < buy.lineno < cap.lineno < legs[1].lineno < sale.lineno < late.lineno < success.lineno
    assert "exit quote skipped" in ast.unparse(cap) and "expired round trip" in ast.unparse(late)
    assert ast.unparse(outer).count("exit quote skipped") == 2
    impact = only(outer, ast.ExceptHandler, lambda n: ast.unparse(n.type) == "route_preview.ImpactLimit")
    suffix = only(impact, ast.IfExp, lambda n: True)
    assert ast.unparse(suffix.test) == "leg == 'entry'"
    assert suffix.body.value == " on entry · exit quote skipped" and suffix.orelse.value == " on exit"
    for handler in (n for n in ast.walk(outer) if isinstance(n, ast.ExceptHandler) and n is not impact):
        assert "{leg}" in ast.unparse(handler)
    bound = ast.unparse(quotes["check_preview_rate"])
    assert "c.quote_usdc_price is not None" in bound and "rate != c.quote_usdc_price" in bound
    assert "not route_preview.priced(c, rate)" in bound and "return clear_quote(c," in bound
    risk = ast.unparse(proof["route_risk"])
    assert "if c.impact_pct > MAX_SLIPPAGE_PCT:" in risk and "return impact_text(c.impact_pct)" in risk
    for name in ("quote_problem", "route_risk"):
        assert "clear_quote" not in ast.unparse(proof[name])
        assert not any(isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)
                       for n in ast.walk(proof[name]))


def synthetic_checks():
    # Independent stage examples. Call counts refer to the outer function only.
    # The cap is an invented test unit; no operational limits are imported.
    def stage(failure="", buy=1, sale=1):
        if failure == "precheck":
            return "unlabelled", 0, None
        if failure in ("preview_guard", "buy_timeout"):
            return "entry", int(failure == "buy_timeout"), None
        if failure == "buy_impact" or buy > 2:
            return "explicit_skip", 1, None
        if failure in ("sale_timeout", "sale_impact", "post_expiry"):
            return "exit", 2, None
        if failure == "bound_price_change":
            return "unlabelled", 2, None
        return "verified", 2, max(buy, sale)

    assert stage("precheck") == ("unlabelled", 0, None)
    assert stage("preview_guard") == ("entry", 0, None)
    assert stage("buy_timeout") == ("entry", 1, None)
    assert stage("buy_impact") == stage(buy=3) == ("explicit_skip", 1, None)
    assert stage("sale_timeout") == stage("sale_impact") == stage("post_expiry") == ("exit", 2, None)
    assert stage("bound_price_change") == ("unlabelled", 2, None)
    assert stage(buy=2, sale=1) == stage(buy=1, sale=2) == ("verified", 2, 2)
    assert stage(buy=1, sale=3) == ("verified", 2, 3)  # A subsequent risk rejection need not clear it.


static_checks()
synthetic_checks()
print("Static source assertions and eight synthetic comparisons passed.")
