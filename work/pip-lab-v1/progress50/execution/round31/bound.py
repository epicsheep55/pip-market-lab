"""Probe the necessary raw-amount bound using only isolated arithmetic."""
import __future__
import ast
from decimal import Decimal, localcontext, ROUND_CEILING
from hashlib import sha256
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
APP = HERE.parents[4] / "outputs" / "crypto_consensus"


def _pinned(name, expected):
    src = (APP / name).read_bytes()
    if sha256(src).hexdigest() != expected:
        raise ValueError("amount source changed")
    return ast.parse(src).body


def _isolate():
    # The four functions below only validate plain numbers, choose limits,
    # and perform decimal arithmetic. No module imports or runtime objects.
    source = _pinned("live/admission.py",
                     "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea")
    constants = _pinned("live/preflight.py",
                        "378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7")
    reviewed = ("require", "_profile", "_entry_rates", "_amount")
    parts = [node for node in source if type(node) is ast.FunctionDef and node.name in reviewed]
    assert tuple(node.name for node in parts) == reviewed and all(not n.decorator_list for n in parts)
    core = runpy.run_path(str(HERE / "cash_cap/rule.py"))["_plan"].__globals__
    env = dict(__builtins__={}, D=Decimal, localcontext=localcontext, ROUND_CEILING=ROUND_CEILING,
               min=min, max=max, int=int, type=type, str=str, isinstance=isinstance, dict=dict,
               Blocked=ValueError, ValueError=ValueError, TypeError=TypeError,
               ArithmeticError=ArithmeticError, MICRO=1_000_000, LAMPORTS=1_000_000_000)
    for name in ("BALANCE", "limits_for", "number"):
        env[name] = core[name]
    for name in ("FEE_CAP", "RENT_CAP"):
        node, = [n for n in constants if type(n) is ast.Assign
                 and getattr(n.targets[0], "id", None) == name]
        env[name] = ast.literal_eval(node.value)
        assert type(env[name]) is int and env[name] > 0
    code = compile(ast.Module(parts, []), "<pinned amount arithmetic>", "exec",
                   flags=__future__.annotations.compiler_flag, dont_inherit=True)
    exec(code, env)
    return env["_amount"], env["RENT_CAP"]


def check(pairs):
    amount, full = _isolate()
    count = 0
    for pair in pairs:
        mode = pair["mode"]
        # Deliberately minimize the conversion of reserved units using the
        # source's mathematical endpoint. No SOL price or fee observation.
        view = dict(risk_mode="balance_no_pause", equity=float(mode), budget=10, funded=True,
                    capital=float(mode), capital_exact=mode, sol_price=.01)
        plan = pair["balance_full_cash_micro"] / 1_000_000
        upper = pair["favorable_upper_bound_micro_usdc"]
        assert pair["both_reference_inputs_exceed_bound"]
        assert upper < min(pair["reference_fixed_micro"], pair["reference_retained_micro"])
        probes = []
        for rate in (.995, .995001, 1., 1.004999, 1.005):
            # The single-unit rent is a mathematical stress input. Actual
            # measurement eligibility and the prior full reserve remain required.
            for reservation in (full, 1):
                result = amount(plan, view, rate, rent=reservation)
                assert 0 < result <= upper
                probes.append(result)
                count += 1
        assert max(probes) == upper
    return count
