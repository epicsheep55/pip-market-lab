"""Clock-only reproduction of trial01 line 186. No app module or worker imports."""

import ast
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parents[2] / "operator"
CASE = "tests/test_connected_paths.py"
CHECKS = "data/market_checks.py"
TEST_PIN = "a3b124d65e1deedcb4ff3d0648355bb143e4128910ce408a9464d90388d77931"
TRIAL_PIN = "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24"
STAGED_PIN = "776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def source(folder, name, pin=None):
    with (BASE / folder / name).open("rb") as f:
        raw = f.read(120000)
    require(pin is None or hashlib.sha256(raw).hexdigest() == pin, "source changed " + name)
    return raw.decode("utf-8")


def clock_only(text):
    # Extract only the two clock reads and the elapsed-time rejection condition.
    fn, = [x for x in ast.parse(text).body if isinstance(x, ast.AsyncFunctionDef) and x.name == "_request"]
    reads = {ast.unparse(x.targets[0]): x.value for x in ast.walk(fn)
             if isinstance(x, ast.Assign) and ast.unparse(x.targets[0]) in ("headers_ns", "elapsed_ns")}
    reject, = [x.test for x in ast.walk(fn) if isinstance(x, ast.If)
               and ast.unparse(x.test).startswith("elapsed_ns < 0")]
    return [compile(ast.Expression(x), "<clock-only>", "eval")
            for x in (reads["headers_ns"], reads["elapsed_ns"], reject)]


def evaluate(code, delay, age=0, date_age=0, ttl=8):
    # The original fixture replaces the module name, leaving its own mock
    # without monotonic_ns. An independently bound clock still advances.
    ticks = iter((10**10, 10**10 + delay))
    ns = {"__builtins__": {}, "max": max, "age": age, "date_age": date_age, "ttl": ttl,
          "time": SimpleNamespace(time=lambda: 1000, monotonic=lambda: 10),
          "_response_clock": lambda: next(ticks)}
    try:
        ns["headers_ns"] = eval(code[0], ns)
        ns["elapsed_ns"] = eval(code[1], ns)
        return "stale" if eval(code[2], ns) else "accepted_clock"
    except AttributeError as exc:
        require(exc.name == "monotonic_ns", "unrelated failure")
        return "unavailable"


def check():
    test = source("trial01", CASE, TEST_PIN)
    require(test == source("staged", CASE, TEST_PIN), "connected test changed")
    require("SimpleNamespace(time=lambda: NOW, monotonic=time.monotonic)" in test
            and "feeds, market_checks, migration," in test and 'patch.object(module, "time", clock)' in test
            and "assertFalse(creator._states[feed.client].long_reads)" in test.splitlines()[185], "fixture")
    original = source("trial01", CHECKS, TRIAL_PIN)
    staged = source("staged", CHECKS, STAGED_PIN)
    require(staged.replace("from time import monotonic_ns as _response_clock\n", "")
            .replace("_response_clock()", "time.monotonic_ns()") == original, "other request edits")
    require("AttributeError, ArithmeticError, TimeoutError" in original
            and 'raise Unavailable("unavailable") from None' in original
            and "except Unavailable as exc:" in original and "contract_safe=False" in original
            and "asyncio.gather(verify_mints(client, candidates)" in original, "blocked path")
    risk = source("trial01", "agents/risk.py")
    pipe = source("trial01", "core/pipeline.py")
    creator = source("trial01", "data/creator.py")
    require("c.contract_safe is not True" in risk and 'vote("RUG_GUARD", False' in risk
            and "creator.public_history(feeds.client, idle=feeds.funded_search)" in pipe
            and 'any(r.get("approved") for r in self.status.get("scans", ()))):' in pipe
            and "creator.public_history(feeds.client, idle=False)" in pipe
            and "state.long_reads =" in creator and "else idle is True" in creator, "approval chain")
    require('patch.object(market, "_response_clock", clock.monotonic_ns)' in
            source("staged", "tests/test_response_age.py"), "synthetic transfer clock")
    old, new = clock_only(original), clock_only(staged)
    require(evaluate(old, 0) == "unavailable", "missing method did not reproduce")
    samples = [(0, 0, 0, True), (1_000_000_000, 7, 6, True), (1_000_000_001, 7, 6, False),
               (1_000_000_000, 6, 7, True), (1_000_000_001, 6, 7, False), (-1, 0, 0, False)]
    for delay, age, date_age, accepted in samples:
        require(evaluate(new, delay, age, date_age) == ("accepted_clock" if accepted else "stale"),
                "elapsed freshness mismatch")
    return {"connected_test_unchanged": True, "line": 186, "zero_delay_trial_failures": 1,
            "staged_clock_cases": len(samples), "accepted": 3, "rejected": 3,
            "clock_binding_changes": 2, "freshness_expression_changes": 0,
            "workers_started": 0, "external_requests": 0}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
