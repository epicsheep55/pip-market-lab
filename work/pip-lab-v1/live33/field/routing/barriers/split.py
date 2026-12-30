"""Offline proposal for trial02 entry_quotes.py lines 204–209.

At the existing refusal only, increment one local aggregate counter for the
first failed condition. Keep the same refusal. Do not store step contents or
identifiers, issue a retry, substitute a value, or change the published label.
"""

import ast
from hashlib import sha256
from pathlib import Path


def cause(step):
    if type(step) is not dict or "bps" not in step:
        return None  # Missing key fails before the split predicate.
    if type(step["bps"]) is not int:
        return "bps_type"
    if not 1 <= step["bps"] <= 10000:
        return "bps_range"
    if step.get("candidateSwaps") not in (None, []):
        return "candidate_swaps"
    return None  # No split refusal here. Other validations still apply.


def check():
    src = Path(__file__).resolve().parents[3] / "operator/trial02/data/entry_quotes.py"
    data = src.read_bytes()
    if sha256(data).hexdigest() != "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c":
        raise AssertionError("Changed trial02 source")
    guard, = (n for n in ast.walk(ast.parse(data)) if isinstance(n, ast.If) and n.lineno == 207)
    if ast.literal_eval(guard.body[0].exc.args[0]) != "unsupported route split":
        raise AssertionError("Wrong refusal")
    predicate = compile(ast.Expression(guard.test), "<split predicate>", "eval")
    counts = dict(bps_type=0, bps_range=0, candidate_swaps=0, clear=0)
    for bps in (True, None, "10000", 10000.0, -1, 0, 1, 9999, 10000, 10001):
        for extra in ({}, {"candidateSwaps": None}, {"candidateSwaps": []},
                      {"candidateSwaps": [{}]}, {"candidateSwaps": False}):
            step = {"bps": bps, **extra}
            refused = eval(predicate, {"__builtins__": {"type": type, "int": int}},
                           {"step": step, "bps": bps})
            tag = cause(step)
            if refused is not (tag is not None):
                raise AssertionError("Changed split outcome")
            counts[tag or "clear"] += 1
    if counts != dict(bps_type=20, bps_range=15, candidate_swaps=6, clear=9) or cause({}) is not None:
        raise AssertionError("Incorrect first-cause partition")
    return counts
