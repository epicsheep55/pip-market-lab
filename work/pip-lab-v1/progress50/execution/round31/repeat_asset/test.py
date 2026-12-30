"""Synthetic predicate checks. No application imports, file state, or live calls."""
from __future__ import annotations

import ast
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as Obj


def source(name, pin):
    raw = (Path(__file__).resolve().parents[6] / "outputs/crypto_consensus" / name).read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("Reviewed source changed")
    return ast.parse(raw)


risk = source("agents/risk.py", "71896e665a3c56ad2041e4660cf2f9c9a3b78d2a449cd0d8f53035d0b15d7dee")
admit = source("live/admission.py", "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea")
book = source("live/book.py", "0d35292618d5a30d3de7cd9fa10b7f8e83935c589ce457b6f190cefecbab5d6b")


def node(tree, line, kind):
    result, = [n for n in ast.walk(tree) if isinstance(n, kind) and n.lineno == line]
    return result


def predicate(expr, **args):
    return eval(compile(ast.Expression(expr), "<pinned predicate>", "eval"), {**env, **args})


# Only plain arithmetic, shape checks and in-memory position predicates.
# Limits are synthetic controls, never derived from an actual profile.
limits = Obj(floor=D("6"), min_entry=D(".42"), max_entry=D(".62"))
builtins = (int, float, bool, str, type, max, min, sum, len, sorted, map, isinstance, ValueError)
env = dict(__builtins__={fn.__name__: fn for fn in builtins}, D=D, Decimal=D,
           _limits=lambda s: (limits.floor, limits.min_entry, limits.max_entry),
           number=lambda v, lo, hi=float("inf"): lo <= v <= hi,
           U64=2**64 - 1, USDC="cash", MICRO=10**6, LAMPORTS=10**9, FRESH=30, MAX_OPEN=3,
           TP1="first", TP2="second", STOPS=("HARD_STOP", "TRAILING_STOP"))
pure = {"_require", "_uint", "_name", "_positive", "_time", "_cost", "_value", "_signal",
        "_exit_units", "_cash_value", "_equity", "_ticket", "can_enter", "exits"}
functions = [n for n in ast.walk(book) if isinstance(n, ast.FunctionDef) and n.name in pure]
assert {n.name for n in functions} == pure and len(functions) == len(pure)
for fn in functions:
    fn.decorator_list = []
exec(compile(ast.Module(functions, type_ignores=[]), "<pure book predicates>", "exec"), env)

# The second vote and exact plan comparison precede _amount; both sizing calls
# precede the position and pending-exit checks. No execution of the surrounding code.
entry = node(admit, 193, ast.AsyncFunctionDef)
events = sorted((n.lineno, ast.unparse(n.func)) for n in ast.walk(entry) if isinstance(n, ast.Call)
                and ast.unparse(n.func) in {"VotingEngine().evaluate", "_amount", "book.can_enter", "book.exits"})
assert events == [(262, "VotingEngine().evaluate"), (268, "_amount"), (274, "_amount"),
                  (279, "book.can_enter"), (279, "book.exits")]
assert "plan.amount == scan['amount']" in ast.unparse(node(admit, 263, ast.Expr))
late = node(admit, 279, ast.Expr).value.args[0]
final_halt = node(admit, 367, ast.Expr).value.args[0]
final_slots = node(admit, 372, ast.Expr).value.args[0]
guards = [(why, node(risk, line, ast.If).test) for why, line in
          (("halt/floor", 68), ("stale/full", 79), ("cash/amount", 81))]
ready_rejection = node(book, 535, ast.If).test
occupied = node(book, 431, ast.Assign).value
add_quarantined = node(book, 432, ast.Expr).value
results = Counter()


def case(expected, *, cash=7_000_000, names=(), residual=0, quarantine=False,
         stale=False, halt=0, cooldown=0, age=0, mark=".5", slot_age=0, reserve_rate="100"):
    now, amount, candidate = 100, .5, "target"
    lots = {name: dict(raw=1, original=1, basis=".5", decimals=0, tier=0, price=mark,
                       high=mark) for name in names}
    s = dict(usdc=cash, usdc_price="1", lamports=10_000_000, sol_price=reserve_rate,
             lots=lots, cooldown={candidate: cooldown}, slot_at=now-slot_age,
             halt_until=halt, funded=True)
    tokens = {candidate: {"raw": residual}, **{k: {"raw": 1} for k in lots}}
    held = predicate(occupied, tokens=tokens)
    predicate(add_quarantined, occupied=held, quarantined={"toy": candidate} if quarantine else {})
    b = Obj(_state=s, owner="synthetic", _observed=now-age, _occupied=held,
            _fresh=set() if stale else set(lots), protective_stops=False)
    # Evaluate the state part of _ready only, never its persistent-state check.
    b._ready = lambda t, for_exit=False: not predicate(
        ready_rejection, self=b, now=t, for_exit=for_exit, s=s, floor=limits.floor)
    b.can_enter = lambda *a: env["can_enter"](b, *a)
    b.exits = lambda t: env["exits"](b, t)
    ctx = Obj(cash=cash/10**6, equity=float(env["_equity"](s)), stale=stale,
              halted=bool(halt), positions=len(lots), limits=limits, plan=Obj(amount=amount))
    # Other unrelated votes, sizing and fees are held favorable, not evaluated.
    first = next((why for why, test in guards if predicate(test, ctx=ctx)), None)
    after = predicate(late, book=b, mint=candidate, debit=500000, now=now)
    if expected == "pending exit":
        assert b.can_enter(candidate, amount, now) and b.exits(now)
    debit_halt = predicate(final_halt, view=s)
    debit_space = predicate(final_slots, count=len(lots)+1)
    assert debit_halt == (halt == 0) and debit_space == (len(lots) < 3)
    actual = first or ("clear" if after else
                       "pending exit" if b.can_enter(candidate, amount, now) else "after sizing")
    assert actual == expected, (expected, actual)
    results[actual] += 1
    return ctx.equity, after


assert case("clear") == (8, True)
assert case("after sizing", residual=1) == (8, False)
assert case("after sizing", quarantine=True) == (8, False)
case("after sizing", names=("target",))
case("clear", names=("unrelated",))
case("clear", names=("one", "two"))
case("stale/full", names=("one", "two", "three"))
case("stale/full", names=("one",), stale=True)
case("after sizing", cooldown=101)
case("clear", cooldown=100)
case("pending exit", names=("one",), mark=".425")
case("clear", names=("one",), mark=".425001")
case("pending exit", names=("one",), mark=".6")
case("clear", names=("one",), mark=".599999")
case("clear", age=30, slot_age=30)
case("after sizing", age=31)
case("after sizing", slot_age=31)
case("halt/floor", halt=101)
case("halt/floor", halt=99)
case("halt/floor", cash=4_999_999)
case("clear", cash=5_000_000)
assert case("cash/amount", cash=499999, reserve_rate="750.0001") == (8, False)
assert case("clear", cash=500000, reserve_rate="750") == (8, True)
print(dict(results), "total", results.total())
