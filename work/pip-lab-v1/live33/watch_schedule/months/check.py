"""Read-only, offline, four-pool trial02 scheduling comparison. Python 3.12 -B -I -S."""
import __future__
import ast
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[1] / "operator" / "trial02"
NOW = 10000
PARTS = {
    "core/models.py": "MAX_AGE Candidate",
    "agents/common.py": "number fresh",
    "agents/proof.py": "count",
    "agents/market.py": "ENTRY_READY turnover_multiple entry_signal",
    "data/review_memory.py": """HARD_SECONDS SOFT_SECONDS CREATOR_SECONDS OFF_BAND_SECONDS
        ROUTE_SECONDS _HOLD _same_market _outside_band directional_counts measured_surge LastReview""",
    "data/feeds.py": """_count _rank _watch_snapshot _active_total _active_pool _entry_hint
        _directional _flow_lead _warming_lead _flow_tier _flow_size _trade_room _inspection_order
        _cost_hint _rotate rotate_weak_lead rotate_warned_lead fee_room _lower_cost_pump _shortlist""",
}


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def code(nodes):
    module = ast.Module(nodes, type_ignores=[])
    check(not any(isinstance(n, (ast.Import, ast.ImportFrom, ast.Await)) for n in ast.walk(module)),
          "unexpected dependency in selected trial02 code")
    return compile(module, "<trial02>", "exec", flags=__future__.annotations.compiler_flag,
                   dont_inherit=True)


def extract():
    definitions = []
    for name, parts in PARTS.items():
        tree = ast.parse((TRIAL / name).read_text(encoding="utf-8-sig"))
        by_name = {n.name: n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
        by_name.update({n.targets[0].id: n for n in tree.body if isinstance(n, ast.Assign)
                        and isinstance(n.targets[0], ast.Name)})
        definitions.extend(by_name[k] for k in parts.split())
    scan = next(n for n in by_name["MarketFeeds"].body if getattr(n, "name", "") == "scan")
    check(ast.literal_eval(scan.args.defaults[-1]) == 3, "scan limit changed")
    # Split only at observation points. Omit provider work, side effects and diagnostics.
    ranges = ((1516, 1524), (1553, 1553), (1563, 1569), (1570, 1573),
              (1574, 1598), (1613, 1616))
    chunks = [[n for n in scan.body if a <= n.lineno <= b] for a, b in ranges]
    for (a, b), nodes in zip(ranges, chunks, strict=True):
        check(nodes[0].lineno == a and nodes[-1].end_lineno == b, "scan source shifted")
    boundary = next(n for n in scan.body if n.lineno == 1617)
    check(ast.unparse(boundary) == "results = await self._inspect_batch(chosen, order, scan_deadline, batch.sources)",
          "inspection interface changed")
    bits = [ast.dump(n) for group in [definitions, *chunks, [boundary]] for n in group]
    digest = sha256("\n".join(bits).encode()).hexdigest()
    valid = {f"{kind}{i}" for kind in ("m", "p") for i in range(1, 5)}
    env = dict(__name__="__main__", dataclass=dataclass, replace=replace,
               Decimal=Decimal, localcontext=localcontext, time=SimpleNamespace(time=lambda: NOW),
               mint_address=valid.__contains__, SKIP=frozenset(), USDC="direct", WSOL="bridge")
    exec(code(definitions), env)
    return env, [code(group) for group in chunks], digest


def trial(env, chunks, *, funded, hints=(), noisy=False, warning=False, retry=False,
          recovery=False, expired=False, one_sided=False):
    # Candidate ordinal is fixed across all variants, regardless of shortlist order.
    C, H = env["Candidate"], env["LastReview"]
    pool = []
    for i, volume in enumerate((8000, 6000, 4000, 3000), 1):
        weak = i == (1 if noisy else 3)
        surge = i == 2 or (not noisy and i == 1)
        age = ((40, 80, 50, 65) if noisy else (90, 80, 40, 65))[i - 1]
        pool.append(C(mint=f"m{i}", symbol="", pair=f"p{i}", price=1.04,
                      dex_id="raydium", quote_mint=env["USDC"], observed_at=NOW-1,
                      age_minutes=age, liquidity_usd=50000, volume_5m=volume,
                      volume_1h=volume*8, volume_windows=3,
                      volume_median_5m=volume/2 if surge else volume,
                      buys_5m=9 if weak else 15, sells_5m=11 if weak else 10,
                      change_5m=4, closes=(1., 1.01, 1.02, 1.03, 1.04)))
    ordinals = {c.mint: i for i, c in enumerate(pool, 1)}
    key = lambda c: (c.mint, c.pair)
    ids = lambda group: [ordinals[c.mint] for c in group]
    check(all(env["_entry_hint"](c, NOW) and env["entry_signal"](c)[0] == env["ENTRY_READY"]
              for c in pool), "four entry-eligible quotes required")
    tiers = [env["_flow_tier"](c, NOW) for c in pool]
    check(tiers == ([1, 3, 2, 2] if noisy else [3, 3, 1, 2]), "tier drift")
    history = {}
    for i in hints:
        c = pool[i - 1]
        stamp = NOW - (env["SOFT_SECONDS"]+1 if expired else 70 if noisy else 35)
        history[key(c)] = H(at=stamp, observed_at=stamp-1, reason="three missing signals",
                            price=.96 if one_sided else c.price, volume=c.volume_5m,
                            liquidity=c.liquidity_usd, venue=c.dex_id, quote_mint=c.quote_mint,
                            repeated=True, flow_shortfall=recovery or tiers[i-1] < 3,
                            weak_creator="synthetic" if one_sided else "",
                            weak_at=stamp-1 if one_sided else 0., one_sided=one_sided)
        check(history[key(c)].penalty(c, NOW) == int(not expired and not one_sided),
              "unexpected pre-rotation penalty")
    ticks = (5 if noisy else 7, 5, 4, 6)
    state = SimpleNamespace(cursor=7, reviewed={c.mint: t for c, t in zip(pool, ticks, strict=True)},
                            prior_reviews=history, client=None, funded_search=funded,
                            search_sol_price=None, migration_priority=False, _resting_reviews={},
                            _reviewed_identity={c.mint: (c.pair, c.dex_id, c.quote_mint) for c in pool},
                            issuer_warnings=frozenset([pool[0].mint] if warning else []))
    # Raw quotes have no ranking windows. scan restores current chart closes only.
    quotes = {c.mint: replace(c, closes=(), volume_windows=None, volume_median_5m=None) for c in pool}
    s = dict(env, self=state, pool=pool, quotes=quotes, held=[], macro={}, limit=3,
             retries=(key(pool[0]),) if retry else ())
    for step, block in enumerate(chunks):
        exec(block, s)
        if step == 2:
            after_rotate, delayed = ids(s["remaining"]), s["rotated"]
        if step == 3:
            shortlist = ids(s["ranked"])
    chosen, order = s["chosen"], s["order"]
    check(len(s["full"]) == 4 and state.cursor == 8, "rotation input changed")
    check(1 <= len(chosen) <= 3 and sorted(order) == list(range(len(chosen))), "invalid batch")
    check(all(c == replace(quotes[c.mint], closes=pool[ordinals[c.mint]-1].closes)
              for c in chosen), "inspection inherited ranking evidence")
    slots = ids(chosen)
    check(len(set(slots)) == len(slots) and slots == ids(s["ranked"]), "invalid membership")
    check((s["rotated"]-delayed) == int(slots != shortlist), "lead replacement mismatch")
    return [after_rotate, shortlist, slots, [slots[i] for i in order]]


def build():
    env, chunks, digest = extract()
    scenarios = {
        "clear": {}, "repeat": dict(hints=(1,)), "three_repeats": dict(hints=(1, 2, 3)),
        "expired": dict(hints=(1,), expired=True), "recovered": dict(hints=(1,), recovery=True),
        "reserved": dict(hints=(1,), retry=True), "warned": dict(warning=True),
        "warned_repeat": dict(warning=True, hints=(1,)), "noisy": dict(noisy=True),
        "noisy_repeat": dict(noisy=True, hints=(1,)),
        "weak_rotation": dict(noisy=True, hints=(1,), one_sided=True),
    }
    rows = {}
    for label, funded in (("reference", False), ("funded", True)):
        r = {name: trial(env, chunks, funded=funded, **params) for name, params in scenarios.items()}
        check(r["clear"] == r["recovered"] == r["expired"] == r["reserved"], "recovery controls")
        check(r["clear"][-1] == ([1, 2, 3] if funded else [1, 3, 2]), "clear slots")
        check(r["repeat"][-1] == ([2, 4, 3] if funded else [2, 3, 4]), "repeat slots")
        check(r["three_repeats"] == [[4]]*4, "three repeated deferrals")
        check(r["noisy"][-1] == ([2, 3, 1] if funded else [2, 1, 3]), "noisy slot")
        check(r["noisy_repeat"][-1] == [2, 3, 4], "noisy alternative")
        check(r["warned_repeat"] == r["repeat"], "warning on deferred lead")
        for name in ("weak_rotation", "warned"):
            check((r[name][1] != r[name][2]) == funded, "lead rotation condition")
            check((4 in r[name][2]) == funded and (1 in r[name][2]) != funded, "substitution")
        rows[label] = r
    return dict(trial02_selected_ast_sha256=digest,
                columns=["after_rotate", "shortlist", "slots", "inspection_order"],
                tiers=dict(ordinary=[3, 3, 1, 2], noisy=[1, 3, 2, 2]), **rows)


def serialized():
    return json.dumps(build(), separators=(",", ":")) + "\n"


def verify():
    result = build()
    check(result == json.loads((HERE / "Counts.json").read_text(encoding="utf-8")), "counts changed")
    print("OK: 22 synthetic trial02 scheduling cases, four viable pools each.")


if __name__ == "__main__":
    verify()
