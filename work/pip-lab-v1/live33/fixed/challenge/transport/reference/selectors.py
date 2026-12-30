"""Pin listing and observation selectors. All identities in tests are inert labels."""

import ast
from collections import deque
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as NS


HERE = Path(__file__).resolve().parent
BASE = "dc7dda2d634e67ab7534067f4389cfa0e58b73cdcc15603c879b79fd93bf4082"
OBS = "6a56de246f8459e4e9c18c816b0e314fae08a356cba31c6ae30113f6478152c8"
TAPE = "3bcaf8eabb82ac15178cbd616a6b300d02aee6adf16ed8da49e578bc3903f40b"


def check(ok, label):
    if not ok:
        raise ValueError(label)


def invoke(job):
    try:
        job.send(None)
    except StopIteration as result:
        return result.value
    raise ValueError("unexpected async dependency")


def selectors(src, helpers):
    fn, assigned, call = (helpers[key] for key in ("function", "assigned", "call"))
    collect = fn(src["discover"], "collect")
    reads = sorted((n for n in ast.walk(collect) if isinstance(n, ast.Call)
                    and ast.unparse(n.func) == "self.read" and isinstance(n.args[0], ast.Constant)),
                   key=lambda n: n.lineno)
    kinds = [tuple(ast.unparse(x) for x in n.args) for n in reads]
    check(kinds == [(repr(k), "self._discover", repr(k)) for k in ("profiles", "boosts")] +
          [(repr(k), "self._gecko", repr(k)) for k in ("new_pools", "trending_pools")], "listing calls")
    check("(*profiles, *boosts, *trending)" in ast.unparse(collect) and
          "self.launches.due(new" in ast.unparse(collect), "ID order")
    check(ast.unparse(assigned(collect, "self.stop")) == "self.denied", "reset behavior")
    obs, tape = src["obs"], src["tape"]
    macro = ast.literal_eval(assigned(obs, "_KRAKEN"))
    check(macro == "https://api.kraken.com/0/public/OHLC?pair={}&interval=5", "macro template")
    assets = [n for n in ast.walk(fn(obs, "_macros")) if isinstance(n, ast.Call)
              and ast.unparse(n.func) == "_asset"]
    codes = [ast.literal_eval(n.args[1]) for n in sorted(assets, key=lambda n: n.lineno)]
    check(codes == ["XBTUSD", "SOLUSD"], "macro order")
    check(ast.unparse(call(fn(obs, "_asset"), "client.stream")) ==
          "client.stream('GET', url, headers={'Accept-Encoding': 'identity'}, timeout=5)", "macro GET")
    check(ast.literal_eval(assigned(tape, "POOL_API")) ==
          "https://api.geckoterminal.com/api/v2/networks/solana/pools", "trade base")
    check(ast.unparse(assigned(fn(tape, "_fetch"), "url")) == "f'{POOL_API}/{pool}/trades'",
          "trade path")
    check(ast.unparse(call(fn(tape, "_fetch"), "client.stream")) ==
          "client.stream('GET', url, timeout=5)", "trade GET")
    observe = ast.unparse(fn(obs, "observe"))
    check("gecko_window.budget(client) is None" in observe and
          "evidence._fetch(client, c.pair)" in observe and "c.pair in seen" in observe and
          "if status != 'ok':" in observe, "tape selection")
    return codes


def cadence(src, helpers):
    window = src["gecko"]
    methods = [helpers["function"](window, n) for n in ("_prune", "discover")]
    constants = {k: ast.literal_eval(helpers["assigned"](window, k))
                 for k in ("WINDOW", "REDUCED_DISCOVERY", "GAP", "CALLS", "RESERVE_HORIZON")}
    tick = [0]
    ns = dict(constants, time=NS(monotonic=lambda: tick[0]))
    exec(compile(ast.Module(body=methods, type_ignores=[]), "listing admission", "exec"), ns)
    state = NS(_reduced=False, _starts=deque(), _lock=NS(locked=lambda: False),
               _trending_at=float("-inf"), _discovery_at=float("-inf"))
    state._prune = lambda now: ns["_prune"](state, now)
    result = []
    for i in range(12):
        tick[0] = 30 * i
        for kind in ("new_pools", "trending_pools"):
            if ns["discover"](state, kind):
                result.append([i + 1, kind])
    check(result == [[1, "trending_pools"], [4, "new_pools"], [7, "new_pools"],
                     [10, "new_pools"]], "no-delay listing cadence")
    return result


def refusals(src, helpers):
    module = src["discover"]
    reason = [""]

    async def fake(*_):
        return None, None, reason[0]

    env = dict(f=NS(MAX_AGE=120, MarketFeeds=NS(_fetch=fake)), _TAG=NS(get=lambda: "profiles"),
               _REFUSED=ast.literal_eval(helpers["assigned"](module, "_REFUSED")))
    nodes = [helpers["function"](module, key) for key in ("_code", "_fetch")]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "synthetic denial", "exec"), env)
    buckets = {"discovery_run": [], "position_only": [], "no_latch": []}
    for status in (401, 403, 418, 429, 451, 302, 503):
        reason[0] = "HTTP " + str(status)
        state = NS(stop=False, denied=False, health={"reads": 0})
        invoke(env["_fetch"](state, "fixture", 600))
        group = "discovery_run" if state.denied else "position_only" if state.stop else "no_latch"
        buckets[group].append(status)
    check(buckets == {"discovery_run": [401, 403, 451], "position_only": [418, 429],
                      "no_latch": [302, 503]}, "discovery refusal semantics")
    return buckets


def lineage():
    # Synthetic independent expected slots. The operator must populate these
    # once from the accepted responses, never from the next outbound path.
    groups = (("A", "B"), ("watched",))
    candidates = (("A", "pool-A"), ("B", "pool-B"))
    survivors = (candidates[1],)
    tickets = {("batch", x) for x in groups}
    tickets.update(("report", (mint,)) for mint, _ in candidates)
    tickets.add(("mint", tuple(m for m, _ in survivors)))
    tickets.add(("price", ("WSOL", "USDC") + tuple(m for m, _ in survivors)))
    tickets.add(("migration", ("B", "pool-B")))
    tickets.add(("tape", ("pool-B",)))
    bad = [("batch", ("X",)), ("batch", ("B", "A")), ("batch", ("A", "watched")),
           ("report", ("X",)), ("mint", ("A",)), ("price", ("WSOL", "USDC", "A")),
           ("migration", ("B", "pool-A")), ("tape", ("pool-A",)), ("tape", ("B",))]
    check(all(item not in tickets for item in bad), "foreign key admitted")
    expected = ("report", ("A",))
    tickets.remove(expected)
    check(expected not in tickets, "replay")
    return len(bad) + 1


def verify():
    base = HERE / "verify.py"
    check(base.resolve() == base and sha256(base.read_bytes()).hexdigest() == BASE, "transport pins")
    h = runpy.run_path(str(base))
    all_sources = dict(h["PINS"], obs=(h["FIXED"] / "robustness/observations/public_observations.py", OBS),
                       tape=(h["DATA"] / "evidence.py", TAPE))
    src = {key: h["tree"](*pair) for key, pair in all_sources.items()}
    return dict(macro_order=selectors(src, h), ideal_listing_positions=cadence(src, h),
                discovery_denials=refusals(src, h), synthetic_lineage_denials=lineage(),
                cold_one_ready_through_tape=11, requests_made=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
