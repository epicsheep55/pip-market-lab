"""PIP-465. Exercise the actual fifth-cycle guard without running the scanner."""

import __future__
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace


S = run_path(str(Path(__file__).with_name("skip_reasons.py")))
P = S["P"]
require = P["require"]
# Python 3.12 syntax of the five pure scheduling functions, excluding docstrings.
PINS = {
    "unreachable": "67d634ad44a4a9c28d9c746a66663729fa8f37e3a81a6dcda0c663fa0bb2b254",
    "below_quote_threshold": "7429c22c708e2c97953e5c9882dbd40f3c7b0a8007e4e99d11cd05893a37bc84",
    "keep_creator_probe": "3a601e7cbfaca52915f2552e5d5453c6090bf73835cd1195060ba853d48ac886",
    "deferred_quotes": "6c3da3b06f2468d2550756bb27b9e36ed5351537301ca0c16f7281aa426fe3fe",
    "market_session": "dadca0840e0f237f539d2885ee9e273f4465e11cfce39d70120e023b6bc19a42",
}


def projection():
    S["verify"]()
    src = P["source"]("core/pipeline.py")
    models = P["source"]("core/models.py")
    values = {ast.unparse(n.targets[0]): n.value for n in models.body if isinstance(n, ast.Assign)}
    require(len(ast.literal_eval(values["ROLE_NAMES"])) == 12
            and P["same"](values["AGENTS"], "tuple(ROLE_NAMES)")
            and ast.literal_eval(values["APPROVALS"]) == 10, "Vote ceiling changed")
    process = P["definition"](P["definition"](src, "Pipeline"), "process")
    require(any(isinstance(n, ast.AugAssign) and ast.unparse(n) == "self.cycle += 1"
                for n in process.body), "Cycle counting changed")
    body = []
    for name, pin in PINS.items():
        fn = P["definition"](src, name)
        if ast.get_docstring(fn) is not None:
            fn.body.pop(0)
        require(sha256(ast.dump(fn).encode()).hexdigest() == pin, f"Changed {name} projection")
        body.append(fn)
    # Only pinned pure functions and synthetic signal outcomes are evaluated.
    # No installed imports, I/O, clock access, request client or prices.
    env = {"__builtins__": dict(len=len, enumerate=enumerate, set=set, sum=sum,
                                 any=any, str=str, isinstance=isinstance),
           "AGENTS": tuple(range(12)), "APPROVALS": 10, "MARKET": "market",
           "SIGNER_LIMITS": (), "OFF_CURVE": "fixed", "PUMP_SHARING": "sharing",
           "accumulation_signal": lambda c: c.flow, "volume_signal": lambda c: c.flow,
           "count": P["count"], "recent_sale": P["recent_sale"], "rug_issues": S["rug_issues"],
           "trigger": S["trigger"], "ENTRY_READY": S["ENTRY_READY"], "fee_room": lambda *_: False}
    exec(compile(ast.Module(body, []), "<bounded scheduling>", "exec",
                 flags=__future__.annotations.compiler_flag, dont_inherit=True), env)
    return env


def series(env, market, kinds, *, client=True, stale=False, full=False):
    book = dict(entry_strategy="market" if market else "original", funded=True,
                authorized=True, connected=True, armed=True, pending=False, stale=stale,
                positions=[None] * (3 if full else 0), mode="live")
    book["market"] = env["market_session"](book)
    require(book["market"] is market, "Roster mismatch")
    self = SimpleNamespace(watching=True, mode="live")
    decisions = Counter()
    clean_runs = []
    deferred = 0
    for cycle in range(1, 16):
        # A new synthetic observation for each cycle. No prior quote or ballot.
        now = 1000.0 + 10 * cycle
        tokens = [SimpleNamespace(source="live", flow=k == "high", dev_at=now, dev_status="done",
                                  dev_prior_launches=int(k == "high"), dev_rugs=0, dev_dumps=0,
                                  mint=f"fiction-{i}", pair=f"pool-{i}", creator="test", seller_wallets=1,
                                  flow_at=now, sale_at=None if k == "absent" else now,
                                  migration_verified=True, risk=k == "risk",
                                  chart="failed" if k == "chart" else "ready") for i, k in enumerate(kinds)]
        require([env["below_quote_threshold"](t) for t in tokens] == [k != "high" for k in kinds],
                "Unexpected vote ceiling")
        deferred_indices = set() if market else env["deferred_quotes"](tokens, book, cycle, now)
        deferred += len(deferred_indices)
        reached = []
        for i, token in enumerate(tokens):
            reason = S["first"](self, True if client else None, token, book,
                                i in deferred_indices, SimpleNamespace(time=lambda: now))
            decisions[reason] += 1
            if reason == "eligible_for_planning":
                reached.append(i)
        if reached:
            clean_runs.append([cycle, reached])
    return dict(gates=dict(decisions), vote_deferrals=deferred, planning=clean_runs)


def check():
    env = projection()
    low = ("low",) * 3
    ready = "eligible_for_planning"
    all_cycles = [[n, [0, 1, 2]] for n in range(1, 16)]
    rotation = [[5, [0]], [10, [1]], [15, [2]]]
    results = {}

    def test(name, market, kinds, expected, gates, **flags):
        result = series(env, market, kinds, **flags)
        require(result["planning"] == expected and result["gates"] == gates, f"{name}: {result}")
        require(not market or result["vote_deferrals"] == 0, "Market used vote deferrals")
        results[name] = {**gates, "deferred_indices": result["vote_deferrals"]}

    test("original", False, low, rotation, {"low_vote": 42, ready: 3})
    test("market", True, low, all_cycles, {ready: 45})
    mixed = ("low", "high", "low")
    test("original_mixed", False, mixed, [[n, [1]] for n in range(1, 16)],
         {"low_vote": 30, ready: 15})
    test("market_mixed", True, mixed, all_cycles, {ready: 45})
    test("original_one_eligible", False, ("risk", "absent", "low"),
         [[5, [2]], [10, [2]], [15, [2]]], {"safety": 15, "sale": 15, "low_vote": 12, ready: 3})
    test("market_chart", True, ("chart",) * 3, [], {"chart": 45})
    for market in (False, True):
        mode = "market_" if market else "original_"
        test(mode+"risk", market, ("risk",) * 3, [], {"safety": 45})
        test(mode+"absent", market, ("absent",) * 3, [], {"sale": 45})
        test(mode+"no_client", market, low, [], {"bypass": 45}, client=False)
        test(mode+"stale", market, low, [], {"account": 45}, stale=True)
        test(mode+"full", market, low, [], {"account": 45}, full=True)
    return dict(cases=len(results), cycles_per_case=15, original_rotation=rotation,
                results=results, issued_calls=0, votes=0)


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
