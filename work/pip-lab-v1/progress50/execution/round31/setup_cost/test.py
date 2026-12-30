"""AST-only public code audit. No application import, execution or state access."""
import ast
import sys
from decimal import Decimal as D, ROUND_CEILING, ROUND_DOWN
from hashlib import sha256
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and __debug__
src = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"
pins = {
    "live/watch": "571f91593a89279cd3f601a83a85d1792fe28c1b296d2880ef0ae5966e33e172",
    "core/supervisor": "3cd5f9c3bbd6d40a512e0ddede4f809cdc8ab55c6ce549c6db43da6b5083f738",
    "core/pipeline": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "core/limits": "17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb",
    "core/models": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/voting_engine": "73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
    "agents/trade": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    "agents/registry": "a5b8273ffcaf78b432b5ae35d4a5339fe384fa2002354c7e9dfc032355f54b59",
}
trees = {}
for path, digest in pins.items():
    raw = (src / (path + ".py")).read_bytes()
    assert sha256(raw).hexdigest() == digest, path
    trees[path.split("/")[-1]] = ast.parse(raw)


def verify(module, *fragments):
    text = ast.unparse(trees[module])
    for fragment in fragments:
        assert fragment in text, (module, fragment)


verify("supervisor", "portfolio = WatchAccount(state)", "pipeline = Pipeline(state, portfolio,")
verify("pipeline", "self.watching = hasattr(portfolio, 'voting_snapshot')",
       "book = self.account.voting_snapshot() if self.watching else self.account.snapshot()",
       "'reference_only': bool(ballot_book.get('reference_only'))")
verify("watch", "limits = limits_for(data)", "equity=None, cash=None, budget=float(BUDGET)",
       "'capital', 'capital_exact'", "risk_mode=limits.mode")
fn, = [n for n in ast.walk(trees["watch"]) if isinstance(n, ast.FunctionDef) and n.name == "voting_snapshot"]
assert [ast.unparse(n) for n in fn.body] == [
    "view = self.snapshot()",
    "if not view['armed'] or view['equity'] is None or view['cash'] is None:\n"
    "    view.update(equity=float(BUDGET), cash=float(BUDGET), reference_only=True)",
    "return view"]
verify("limits", "BUDGET = Decimal('10.00')", "FLOOR = Decimal('8.50')",
       "MIN_ENTRY = Decimal('0.50')", "MAX_ENTRY = Decimal('1.00')",
       "mode = view.get('risk_mode', FIXED)", "resolved = balance_limits(view['capital_exact'])",
       "capital * Decimal('.05')", "rounding=ROUND_CEILING", "capital * Decimal('.10')",
       "rounding=ROUND_DOWN", "Limits(BALANCE, Decimal(0), lower, upper)")
verify("trade", "limits = limits_for(book)", "allocation = '0.05'", "allocation = '0.075'",
       "allocation = '0.10'", "target = max(limits.min_entry, equity * Decimal(allocation))",
       "cap = min(limits.max_entry, cash, equity / 10)",
       "gas = GAS_USD if calm else round(GAS_USD + 0.01, 2)", "not book.get('reference_only')")
verify("models", "APPROVALS = 10", "GAS_USD = 0.02")
verify("voting_engine", "plan, limits = plan_and_limits(token, book)",
       "book['equity'], book['cash']", "bool(book.get('reference_only'))", "yes >= APPROVALS")
declines = set()
for n in ast.walk(trees["trade"]):
    if isinstance(n, ast.If) and ast.unparse(n.test) == "ctx.reference_only":
        call = n.body[-1].value
        assert isinstance(n.body[-1], ast.Return) and ast.unparse(call.func) == "vote"
        assert ast.literal_eval(call.args[1]) is False
        agent = ast.literal_eval(call.args[0])
        verify("registry", f"'{agent}': {agent.lower()}")
        declines.add(agent)
assert declines == {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
roles, = [ast.literal_eval(n.value) for n in trees["models"].body
          if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "ROLE_NAMES"]
assert len(roles) == 12 and len(roles.keys() - declines) == 9


def cents(equity, cash, capital=None):
    # Independent arithmetic on invented values, in cents.
    low, high = (50, 100) if capital is None else (
        int((capital * D(".05")).to_integral_value(rounding=ROUND_CEILING)),
        int((capital * D(".10")).to_integral_value(rounding=ROUND_DOWN)))
    return tuple(int(min(high, cash, equity / D(10), max(low, equity * pct)))
                 for pct in map(D, (".05", ".075", ".10")))


assert cents(1000, 1000) == (50, 75, 100)
assert cents(1000, 1000, 828) == (50, 75, 82)
assert cents(828, 828, 828) == (42, 62, 82)
assert cents(1000, 1000, 800) == (50, 75, 80)
assert cents(800, 800, 800) == (40, 60, 80)
assert cents(800, 39, 800) == (39, 39, 39)
print("8 source pins, 3 automatic declines and 6 synthetic sizing cases verified")
