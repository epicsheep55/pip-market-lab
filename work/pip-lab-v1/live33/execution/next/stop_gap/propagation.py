"""PIP-461. Follow one stale-body error through pure public result expressions."""
import ast
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS


HERE = Path(__file__).resolve().parent


def check():
    audit = run_path(str(HERE / "audit.py"))
    at, read = audit["at"], audit["read"]
    modules = read()
    migration, pipeline = modules["data/migration"], modules["core/pipeline"]
    data = (HERE.parent / "data/market_checks.py").read_bytes()
    assert sha256(data).hexdigest() == "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24"
    market = ast.parse(data)
    raised = at(market, ast.Raise, 94).exc
    assert raised.func.id == "Unavailable"
    why = ast.literal_eval(raised.args[0])
    assert why == "stale or invalid response"

    def expression(node, **values):
        env = dict(str=str, len=len, set=set, replace=lambda c, **kw: NS(**{**vars(c), **kw}),
                   __builtins__={}, **values)
        return eval(compile(ast.Expression(node), "<pinned public expression>", "eval"), env)

    def failure(tree, line):
        handler = at(tree, ast.ExceptHandler, line)
        assert handler.type.id == "Unavailable" and handler.name == "exc"
        return handler.body[0].value

    old = NS(mint="A", pair="P", token_program="standard", notes=(), mint_check="verified",
             mint_decimals=6, contract_safe=True, quote_check="prior positive mark", price="independent",
             quote_full=True, migration_verified=True, migration_at=1, migration_source="prior",
             migration_mint="A", migration_pool="P", migration_status="verified")
    exc = Exception(why)
    issue = expression(failure(market, 151), exc=exc)
    assert issue == why

    def blocked(c, reason):
        return expression(at(market, ast.Return, 110).value, c=c, program="", why=reason)

    withheld = expression(at(market, ast.Return, 155).value, issue=issue, _blocked=blocked,
                          candidates=[old, NS(**{**vars(old), "mint": "B"})])
    assert withheld[1:] == (why, None)
    for c in withheld[0]:
        assert c.mint_check == why and c.mint_decimals is None and c.contract_safe is False
        assert c.token_program == old.token_program and c.notes[-1] == "Mint check: " + why
    empty = expression(failure(market, 218), exc=exc)
    assert empty == ({}, why)
    assert at(pipeline, ast.Await, 1013).value.args[4].value is True  # plan_quotes
    assert not expression(at(market, ast.If, 233).test, viable=[0], wallet_active=False, plan_quotes=True)
    for mint_failed, mark_failed in ((False, True), (True, False), (True, True)):
        checked, state, slot = withheld if mint_failed else ([old], "verified", 20)
        # A sentinel returned at the right slot must still disappear if the mint read fails.
        raw_marks, label = empty if mark_failed else ({"A": (object(), 20)}, "")
        marks = expression(at(market, ast.Assign, 224).value, raw_marks=raw_marks, slot=slot)
        assert not marks
        if not label:
            label = expression(at(market, ast.Assign, 227).value, slot=slot)
        checked = expression(at(market, ast.Assign, 229).value, checked=checked,
                             marks=marks, wallet_active=False)
        result, status = expression(at(market, ast.Return, 243).value, checked=checked,
                                    state=state, label=label)
        assert status["Jupiter"] == (why if mark_failed else "waiting for finalized slot")
        assert status["Solana mint"] == (why if mint_failed else "verified")
        assert all(c.quote_check == "no Jupiter USD mark" for c in result)
        assert all(c.price == "independent" and c.quote_full is True for c in result)
        assert all(c.contract_safe is (not mint_failed) for c in result)

    def migration_result(verified, status, stamp=None):
        return expression(at(migration, ast.Return, 112).value, c=old, verified=verified,
                          status=status, stamp=stamp)

    moved = expression(failure(migration, 174), exc=exc, result=migration_result)
    merged = expression(at(pipeline, ast.Return, 484).value, checked=old, moved=moved)
    assert merged.migration_verified is None and merged.migration_at is None
    assert merged.migration_source == merged.migration_mint == merged.migration_pool == ""
    assert merged.migration_status == why
    # A separate live route check with a client clears the old pair on an explicit skip
    # or refresh. The screen expressions above do not perform that check.
    entry = modules["data/entry_quotes"]
    assert ast.unparse(at(pipeline, ast.Return, 531).value) == "clear_quote(token, reason)"
    assert ast.unparse(at(entry, ast.Assign, 380).value) == "clear_quote(c, '')"
    cleared = expression(at(entry, ast.Return, 359).value, c=old, reason=why)
    assert cleared.quote_full is False and cleared.quote_at is cleared.exit_quote_at is None
    assert cleared.entry_quote_raw is cleared.tokens_quote_raw is cleared.return_quote_raw is None
    return dict(screen_error_combinations=3, blocked_mints=2, old_mark_reused=False,
                independent_price_and_pair_untouched_by_screen=True, migration="unknown",
                separate_route_clear=True, original_error=why, public_requests_made=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
