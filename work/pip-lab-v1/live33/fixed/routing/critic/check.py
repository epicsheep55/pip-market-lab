"""Independent clock and preselection challenge. No client or app imports."""
from __future__ import annotations
import ast
from pathlib import Path
import runpy
from types import SimpleNamespace as Record

HERE = Path(__file__).resolve().parent


def require(test, why):
    if not test:
        raise ValueError(why)


def guards():
    base = HERE.parents[2] / "operator/trial02"
    ns = dict(USDC="U", WSOL="W", TOKEN_PROGRAM="standard", TOKEN_2022="restricted",
              canonical_pump_address=lambda c: c.canonical)
    for file, names in (
        ("core/models.py", {"MAX_AGE"}),
        ("agents/common.py", {"fresh", "number"}),
        ("agents/risk.py", {"rug_issues", "MAX_SINGLE", "MAX_TOP10", "MIN_LOCKED", "MIN_AGE_MINUTES", "MIN_DEPTH"}),
        ("agents/proof.py", {"migration_problem", "MIGRATION_TTL"}),
        ("data/route_preview.py", {"eligible", "priced"}),
    ):
        tree = ast.parse((base / file).read_text(encoding="utf-8-sig"))
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names
                 or isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in names]
        require(len(nodes) == len(names) and not any(isinstance(t, (ast.Import, ast.ImportFrom, ast.Await))
                for n in nodes for t in ast.walk(n)), "unexpected source " + file)
        exec(compile(ast.Module(nodes, []), file, "exec"), ns)
    return ns


def fixture():
    book = dict(mode="live", reference_only=True, connected=False, armed=False, authorized=False,
                funded=True, pending=False, positions=[], stale=[], halt_until=0, usdc_price=.997)
    token = Record(mint="test", pair="pool", source="live", dex_id="pumpswap", quote_mint="U",
                   mint_decimals=6, token_program="standard", mint_check="verified", price=.02,
                   migration_verified=True, migration_source="fixture", migration_pool="pool",
                   migration_mint="test", migration_at=1000., observed_at=1000., audit_at=970.,
                   contract_safe=True, mint_disabled=True, freeze_disabled=True, age_minutes=30,
                   top10_pct=20, largest_pct=3, lp_locked_pct=100, dev_rugs=0, dev_dumps=0,
                   liquidity_usd=50000, canonical=True)
    return book, token


def check():
    choose = runpy.run_path(str(HERE.parent / "second/select_preview.py"))["preview_rate"]
    n = guards()
    book, token = fixture()
    options = dict(mode="live", watching=True, disarmed=True, now=1000., rate=1.0,
                   eligible=n["eligible"], priced=n["priced"])

    def decide(c=token, b=book, amount=.5, **details):
        return choose(b, c, amount, **(options | details))

    def problem(*args):
        raise ValueError("artificial missing input")

    # A bare scalar and a proven rate would be indistinguishable at this interface.
    for amount in (.50, .75, .82):
        for funded in (True, False):
            require(decide(amount=amount, b=book | {"funded": funded}) == 1., "positive control")
    for stamp in ("observed_at", "migration_at"):
        for value, valid in ((910., True), (909.999, False), (1000., True), (1000.001, False),
                             (None, False), (True, False), (float("nan"), False)):
            changed = Record(**(vars(token) | {stamp: value}))
            require((decide(changed) == 1.0) == valid, ("clock", stamp, value))
    for field in ("mint_decimals", "token_program", "contract_safe", "observed_at", "price",
                  "migration_at", "migration_pool", "migration_mint", "migration_source"):
        partial = Record(**{k: v for k, v in vars(token).items() if k != field})
        require(decide(partial) is None, "missing " + field)
    for cb in ("eligible", "priced"):
        for bad in (problem, lambda *args: 1, lambda *args: None):
            require(decide(**{cb: bad}) is None, "partial callback " + cb)
    for rate in (None, False, True, .99499, 1.00501, float("nan")):
        require(decide(rate=rate) is None, "fallback to historical rate")
    require(decide(rate=.995) == .995 and decide(rate=1.005) == 1.005, "inclusive conversion bounds")
    waiting = Record(**(vars(token) | {"observed_at": 910.5}))
    require(decide(waiting) == 1.0 and decide(waiting, now=1000.5) == 1.0, "boundary")
    require(decide(waiting, now=1000.501) is None and n["eligible"](waiting, 1000.501)
            and n["priced"](waiting, 1.0) and not n["rug_issues"](waiting, 1000.501), "queue witness")
    old = Record(**(vars(token) | {"observed_at": 880.5}))
    require(not n["rug_issues"](old, 1000.) and n["rug_issues"](old, 1001.) == ["stale quote"]
            and n["eligible"](old, 1001.) and n["priced"](old, 1.) and decide(old) is None,
            "legacy market freshness boundary")
    delayed_migration = Record(**(vars(token) | {"migration_at": 910.5}))
    require(not n["eligible"](delayed_migration, 1000.501), "migration age not rechecked")
    return dict(clock_inputs=14, partial_inputs=9, callback_refusals=6, no_book_fallback=6,
                selection_age=89.5, delayed_age=90.001, repeated_selector_refused=True,
                preview_helpers_accept_stale_observation=True, scalar_has_provenance=False,
                provider_requests=0)


if __name__ == "__main__":
    print(check())
