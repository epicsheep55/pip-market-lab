"""Read-only AST comparison for data/entry_quotes.py:24,315,322-347.

Reference SHA-256 2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c.
Only the reverse mismatch refusal and its local bindings are compared.
A change requires review, even if mathematically equivalent. Matching cannot
validate callers, parser helpers, earlier paths or later retry behavior.
"""

import ast


# Minimal syntax fixture. The omitted argument list, unrelated validation,
# impact message and retry selection are outside the comparison.
_FIXTURE = '''
_LEG_SECONDS = 4.5
async def _leg(*, plan, entry=None):
    minimum = _raw(data.get("otherAmountThreshold"))
    impact = _impact(data)
    try:
        _route(c, data, src, dst, raw, out)
    except _BridgeMismatch as exc:
        now = time.monotonic()
        start = max(now, pace.due)
        if impact > MAX_SLIPPAGE_PCT:
            raise Unavailable("fixture")
        if (alternate or now < pace.next_alternate
                or start + (2 if entry is None else 1) * _LEG_SECONDS > deadline):
            raise
        if entry is not None:
            entry_at, entry_impact = entry
            gas = plan.gas_usd
            latest_age = 12 - (start - now) - _LEG_SECONDS
            if (entry_impact > MAX_SLIPPAGE_PCT or not 0 <= time.time() - entry_at <= latest_age
                    or type(gas) not in (float, int) or not 0 <= gas <= .10
                    or Decimal(minimum) < (Decimal(str(plan.amount)) * Decimal(".95")
                                            + 2 * Decimal(str(gas))) * 1_000_000):
                raise
        return "fixture"
'''


def _assignment(body, name):
    node, = (s for s in body if isinstance(s, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in s.targets))
    return node


def _signature(text):
    module = ast.parse(text.removeprefix("\ufeff"))
    delay = _assignment(module.body, "_LEG_SECONDS")
    leg, = (s for s in module.body if getattr(s, "name", None) == "_leg")
    if not isinstance(leg, ast.AsyncFunctionDef) or not {"plan", "entry"} <= {
        a.arg for a in leg.args.kwonlyargs
    }:
        raise ValueError("changed plan or entry parameters")
    minimum = _assignment(leg.body, "minimum")
    impact = _assignment(leg.body, "impact")
    branch, = (s for s in leg.body if isinstance(s, ast.Try) and any(
        isinstance(h.type, ast.Name) and h.type.id == "_BridgeMismatch" for h in s.handlers))
    handler, = branch.handlers
    if (branch.orelse or branch.finalbody or handler.name != "exc"
            or not minimum.lineno < impact.lineno < branch.lineno):
        raise ValueError("changed branch or binding order")
    for node in ast.walk(leg):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            if node.id in {"plan", "entry", "_LEG_SECONDS"} or (
                node.id == "minimum" and node.lineno > minimum.lineno
            ):
                raise ValueError("rebound input")
    now, start, impact_check, time_check, refusal = handler.body[:5]
    if (not isinstance(impact_check, ast.If) or impact_check.orelse
            or len(impact_check.body) != 1 or not isinstance(impact_check.body[0], ast.Raise)):
        raise ValueError("changed precondition")
    return tuple(ast.dump(node) for node in (
        delay, minimum, impact, *branch.body, handler.type, now, start,
        impact_check.test, time_check, refusal,
    ))


_ORIGINAL = _signature(_FIXTURE)


def check(text: str) -> bool:
    """Parse supplied source without executing or importing it."""
    if type(text) is not str:
        return False
    try:
        return _signature(text) == _ORIGINAL
    except (ValueError, SyntaxError, RecursionError):
        return False


def tests() -> int:
    assert check(_FIXTURE)
    assert check("# comment\n" + _FIXTURE.replace("1_000_000", "1000000"))
    assert check(_FIXTURE.replace('return "fixture"', 'return "other hint"'))
    assert not check(_FIXTURE + "(")
    mutants = (
        ("Decimal(minimum) <", "Decimal(minimum) <="),
        ("Decimal(minimum)", "Decimal(minimum + 1)"),
        ("otherAmountThreshold", "outAmount"),
        ("Decimal(minimum)", "Decimal(out)"),
        ("impact = _impact(data)", "minimum = out\n    impact = _impact(data)"),
        ("plan.amount", "raw"),
        ("plan.gas_usd", "plan.fee_pct"),
        ("gas <= .10", "gas <= .20"),
        ("+ 2 *", "+ 1 *"),
        ("+ 2 *", "+ 3 *"),
        ('".95"', '".94"'),
        ("1_000_000", "100_000"),
        ("12 - (start", "13 - (start"),
        ("4.5", "3.5"),
        ("<= latest_age", "< latest_age"),
        ("time.time() - entry_at", "time.time() - now"),
        ("entry is not None", "entry is None"),
        ("as exc:", "as plan:"),
        ('raise Unavailable("fixture")', "return None"),
        ("                raise\n", "                pass\n"),
        ("gas = plan.gas_usd", "return None\n            gas = plan.gas_usd"),
        ("except _BridgeMismatch", "except Exception"),
    )
    for before, after in mutants:
        changed = _FIXTURE.replace(before, after, 1)
        assert changed != _FIXTURE
        ast.parse(changed)
        assert not check(changed), before
    return 4 + len(mutants)
