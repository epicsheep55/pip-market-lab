"""In-memory scan binding checks against the unapplied reference-rate proposal."""
import __future__
import ast
from dataclasses import dataclass, replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Obj

HERE = Path(__file__).resolve().parent
PRIOR = runpy.run_path(str(HERE.parent / "verify.py"))
PROPOSAL = HERE.parents[1] / "lead/reference_rate.py"
require, source = PRIOR["require"], PRIOR["source"]


class NoTimer:
    async def __aenter__(self):
        pass

    async def __aexit__(self, *args):
        pass


def complete_projection(c, now, **audit_changes):
    """Execute only _complete with adversarial in-memory audit and migration results."""
    fn = PRIOR["functions"](ast.walk(source("core/pipeline.py")))["_complete"]
    async def audit(client, candidate):
        return replace(candidate, **audit_changes)
    async def migration(client, candidate):
        return replace(candidate, migration_status="synthetic completion")
    env = dict(__name__="__main__", replace=replace, time=Obj(time=lambda: now),
               os=Obj(getenv=lambda *a: ""), rug_issues=lambda *a: (),
               cross_check=audit, enrich_migration=migration,
               asyncio=Obj(gather=PRIOR["both"], timeout=lambda n: NoTimer()))
    exec(compile(ast.Module([fn], []), "<_complete>", "exec",
                 flags=__future__.annotations.compiler_flag, dont_inherit=True), env)
    return PRIOR["finish"](env["_complete"](Obj(watching=True), object(), c))


def candidate_type():
    nodes = PRIOR["definitions"](source("core/models.py"), "Candidate")
    env = dict(__name__="__main__", dataclass=dataclass)
    exec(compile(ast.Module(nodes, []), "<Candidate>", "exec",
                 flags=__future__.annotations.compiler_flag, dont_inherit=True), env)
    return env["Candidate"]
