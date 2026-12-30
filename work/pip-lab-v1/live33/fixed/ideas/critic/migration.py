"""Only the migration prerequisite is inspected. Build itself is never invoked."""
import ast
import asyncio
from dataclasses import replace
from pathlib import Path
import runpy


def verify():
    here = Path(__file__).resolve().parent
    driver = runpy.run_path(str(here.parent / "lead" / "risk_cases.py"))
    from agents.market import migration
    from agents.proof import migration_problem

    # Staged route_preview.eligible requires this conjunct even before other checks.
    src = here.parents[2] / "operator/trial02/data/route_preview.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    fn, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "eligible"]
    ret, = fn.body
    assert isinstance(ret, ast.Return) and isinstance(ret.value, ast.BoolOp)
    assert isinstance(ret.value.op, ast.And)
    assert "not migration_problem(c, now)" in map(ast.unparse, ret.value.values)

    base = driver["fixture"](quoted=True, liquidity=30000, returned=515000)
    rows = {}
    for state, expected in ((None, ("YES", "YES", "NO", 0, False)),
                            (False, ("YES", "NO", "NO", 98, False)),
                            (True, ("YES", "YES", "YES", 88, True))):
        ctx = replace(base, token=replace(base.token, migration_verified=state))
        rug, macro, _ = driver["evaluate"](ctx)
        own = asyncio.run(migration(ctx))
        rows[str(state)] = (rug["vote"], macro["vote"], own["vote"], own["confidence"],
                            not migration_problem(ctx.token, ctx.now))
        assert own["agent"] == "MIGRATION" and rows[str(state)] == expected, rows
    return {"order": ["rug", "macro", "migration", "confidence", "migration_prerequisite_only"],
            "synthetic": rows}


if __name__ == "__main__":
    print(verify())
