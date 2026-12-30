"""Load only sealed, pure arithmetic and reference definitions. Never start the study."""
import ast
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, localcontext
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from typing import Literal, TypedDict


HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]/'live33/fixed/operator/sixty'
TRIAL = STUDY.parent/'trial03'
TRIAL_PIN = '0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6'
CODE_PIN = 'c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f'


def need(ok):
    if not ok:
        raise ValueError("Unbound projection or different study")


def inspect_source():
    manifest = TRIAL.with_suffix('.json').read_bytes()
    need(sha256(manifest).hexdigest() == TRIAL_PIN)
    pins = json.loads(manifest)
    trees = {}
    for filename in ("agents/common.py", "agents/trade.py", "agents/proof.py", "agents/market.py",
                     "agents/risk.py", "agents/strength.py", "agents/registry.py",
                     "core/voting_engine.py", "core/models.py", "core/limits.py"):
        raw = (TRIAL / filename).read_bytes()
        need(sha256(raw).hexdigest() == pins[filename])
        trees[Path(filename).stem] = ast.parse(raw)
    study = (STUDY/'v4.py').read_bytes()
    need(sha256(study).hexdigest() == CODE_PIN)
    trees['v4'] = ast.parse(study)
    return trees


def chosen(tree, names):
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    need({node.name for node in functions} == set(names))
    return functions


def static_contract(trees, env):
    registry = next(n for n in trees['registry'].body if isinstance(n, ast.AnnAssign)
                    and n.target.id == 'VOTERS')
    functions = dict(zip((k.value for k in registry.value.keys),
                         (v.id for v in registry.value.values), strict=True))
    need(tuple(functions) == env['AGENTS'] and len(functions) == 12)
    known = {node.name for source in ('trade', 'risk', 'market')
             for node in trees[source].body if isinstance(node, ast.AsyncFunctionDef)}
    need(set(functions.values()) <= known)
    mandatory = next(n for n in trees['strength'].body if isinstance(n, ast.Assign)
                     and n.targets[0].id == 'REQUIRED')
    required = sorted(ast.literal_eval(mandatory.value.args[0]))
    eval_call = next(n for n in ast.walk(trees['v4']) if isinstance(n, ast.Call)
                     and ast.unparse(n.func) == 'self.engine.evaluate')
    need(not eval_call.keywords and len(eval_call.args) == 3)
    guard, save = [n.value for n in ast.walk(trees['v4'])
                   if isinstance(n, ast.Expr) and n.lineno in {958, 962}]
    guard_values = guard.args[0].values
    comparison = guard_values[1].comparators[0]
    captured_view = guard_values[-1].left.value
    saved_amount = next(k.value for k in save.keywords if k.arg == 'target_8')
    need([ast.unparse(x) for x in (comparison, captured_view, saved_amount)] ==
         ['make_plan(token, EIGHT)', 'sized(token)', 'amount(make_plan(token, EIGHT))'])
    snippets = [compile(ast.Expression(x), 'v4:diagnostics', 'eval') for x in
                (comparison, captured_view, saved_amount)]
    return functions, required, snippets


def setup(eight, reference):
    need(eight['reference_only'] is reference['reference_only'] is True)
    need(eight['connected'] is reference['connected'] is False)
    trees = inspect_source()
    # The sealed definitions use only the following standard types and constants.
    env = dict(__name__='__main__', Decimal=Decimal, ROUND_CEILING=ROUND_CEILING,
               ROUND_DOWN=ROUND_DOWN, localcontext=localcontext, Mapping=Mapping, math=math,
               dataclass=dataclass, field=field, Literal=Literal, TypedDict=TypedDict, re=re,
               EIGHT=eight, REFERENCE=reference, need=need)
    body = [ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)]
    for src in ('limits', 'models'):
        body += [n for n in trees[src].body if isinstance(n, (ast.ClassDef, ast.FunctionDef,
                                                               ast.Assign, ast.If))]
    body += [n for n in trees['proof'].body if isinstance(n, ast.Assign)]
    body += chosen(trees['common'], ['number', 'fresh', 'vote', 'missing'])
    body += chosen(trees['proof'], ['count', 'quote_problem', 'impact_text', 'quoted_costs', 'route_risk'])
    body += chosen(trees['trade'], ['make_plan', 'plan_and_limits'])
    body += chosen(trees['v4'], ['sized', 'features', 'amount'])
    body += chosen(trees['voting_engine'], ['valid', 'tally'])
    need(not any(isinstance(x, ast.Import) for n in body for x in ast.walk(n)))
    exec(compile(ast.fix_missing_locations(ast.Module(body=body, type_ignores=[])),
                 'sealed-definitions', 'exec', dont_inherit=True), env)
    functions, required, snippets = static_contract(trees, env)
    count = Counter()
    pure = env["make_plan"]

    def metered(c, book):
        need(book is eight or book is reference)
        count['reference' if book is reference else 'eight'] += 1
        return pure(c, book)

    env.update(make_plan=metered, count_calls=count, snippets=snippets,
               functions=functions, optional_required=required)
    return env
