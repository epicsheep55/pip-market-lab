"""Exercise the original selection call sequence without importing the application."""
import ast
import runpy
from pathlib import Path
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
SYNTHETIC = runpy.run_path(str(HERE.parents[1] / "months/round3/check.py"))
ROOT, NOW, sample = (SYNTHETIC[k] for k in ("ROOT", "NOW", "sample"))


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def fragments():
    ops, _ = SYNTHETIC["load"]()
    ops.update(time=Box(time=lambda: NOW), ENTRY_READY="ready", entry_signal=lambda _: ("ready",),
               fee_room=lambda *_: False, _lower_cost_pump=lambda *_: False)
    for path, names in [
        ("core/models.py", "ROLE_NAMES AGENTS APPROVALS"),
        ("agents/risk.py", "MIN_DEPTH MIN_AGE_MINUTES MIN_LOCKED MAX_TOP10 MAX_SINGLE rug_issues"),
        ("agents/strength.py", "MARKET ORIGINAL WARNINGS warning"),
        ("data/review_memory.py", "LOOKBACK _WEAK _flow_shortfall _repeat_issue _reason _weak_creator remember"),
        ("data/feeds.py", "_shortlist _flow_size _trade_room _cost_hint rotate_weak_lead rotate_warned_lead"),
    ]:
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8-sig"))
        def name(node):
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                return node.targets[0].id
            return getattr(node, "name", "")
        nodes = [n for n in tree.body if name(n) in names.split()]
        require(len(nodes) == len(names.split()), path)
        part = ast.Module(nodes, [])
        require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(part)), path)
        exec(compile(part, "<synthetic inputs only>", "exec"), ops)
    feeds, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MarketFeeds"]
    scan, = [n for n in feeds.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "scan"]
    # Keep the exact state pruning, pre-shortlist snapshot, ordering, conditional
    # replacements and recency restoration. No surrounding scanner I/O.
    start, = [i for i, n in enumerate(scan.body) if ast.unparse(n).startswith("present = ")]
    end, = [i for i, n in enumerate(scan.body) if ast.unparse(n).startswith("self._reviewed_identity = ")]
    block = ast.Module(scan.body[start:end+1], [])
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom, ast.Await)) for n in ast.walk(block)), "I/O")
    return ops, compile(block, "<selection only>", "exec")


def original_history(ops, roster, count=2):
    history = {}
    for delta in (90, 45)[-count:]:
        at = NOW - delta
        c = sample(0, surge=False)
        vars(c).update(observed_at=at - 15, audit_at=at, contract_safe=True, mint_disabled=True,
                       freeze_disabled=True, largest_pct=5, top10_pct=20, lp_locked_pct=100,
                       dev_rugs=0, dev_dumps=0, migration_verified=None)
        record = dict(roster=roster, source="live", at=at, mint=c.mint, evidence=vars(c),
                      approved=False, entered=False, event="skip", faults=[], reference_only=True,
                      vetoes=[], yes=1, votes=[dict(agent=k, vote="YES" if k == "RUG_GUARD" else "NO")
                                              for k in ops["AGENTS"]])
        ops["remember"](history, record, NOW)
    return history


def check():
    ops, block = fragments()
    original = original_history(ops, ops["ORIGINAL"])
    market = original_history(ops, ops["MARKET"])
    single = original_history(ops, ops["ORIGINAL"], 1)
    require(ops["LOOKBACK"] == 600 and ops["SOFT_SECONDS"] == 110, "recency constants")
    require(not market and len(original) == 1, "roster filter")
    key, = original.keys()
    previous = original[key]
    require(previous.repeated and previous.reason == "three missing signals" and previous.flow_shortfall
            and not single[key].repeated, "repeat creation")
    require(ops["warning"](Box(dev_rugs=0, dev_dumps=0, dev_status="unresolved project risk")),
            "synthetic issuer warning")

    def case(*, newer=True, protected=False, other_pair=False, gap=1, warned=0,
             identity_change=False, history=original):
        target = sample(0, newer=newer, surge=True)
        pool = [target] + [sample(i, surge=False) for i in (1, 2, 3)]
        for c in pool:
            c.migration_verified, c.creator = None, ""
        require(previous.penalty(target, NOW) == 1 and ops["_flow_lead"](target, NOW)
                and ops["_entry_hint"](target, NOW), "actual recovery predicates")
        # An old timestamp would already be 125 seconds old here. Keep
        # quote freshness constant while checking the separate 110 s hold.
        fresh_probe = sample(0, newer=True, surge=True)
        require(previous.penalty(fresh_probe, previous.at + 110) == 1 and
                previous.penalty(fresh_probe, previous.at + 111) == 0, "independent time boundary")
        if not newer:
            require(previous.penalty(target, previous.at + 110) == 0, "expired quote control")
        reviewed = {c.mint: 14 for c in pool[1:]}
        if gap is not None:
            reviewed[target.mint] = 20 - gap
        identities = {c.mint: (c.pair, c.dex_id, c.quote_mint) for c in pool}
        if identity_change:
            identities[target.mint] = ("other", target.dex_id, target.quote_mint)
        warnings = frozenset() if warned is None else frozenset({pool[warned].mint})
        state = Box(cursor=20, reviewed=reviewed, _reviewed_identity=identities, _resting_reviews={},
                    prior_reviews=history, search_sol_price=None, issuer_warnings=warnings,
                    migration_priority=True)
        retries = (key,) if protected else ((key[0], "other"),) if other_pair else ()
        trace = {}
        def observe(fn):
            def invoke(*args, **kwargs):
                result = fn(*args, **kwargs)
                members = result[0] if fn.__name__ == "_rotate" else result
                trace[fn.__name__] = tuple(pool.index(c) for c in members)
                return result
            return invoke
        traced = {name: observe(ops[name]) for name in
                  ("_rotate", "_shortlist", "rotate_weak_lead", "rotate_warned_lead")}
        scope = dict(ops, **traced, self=state, full=pool, limit=3, funded_search=True, retries=retries)
        exec(block, scope)
        require(trace["rotate_weak_lead"] == trace["_shortlist"], "weak replacement unexpected")
        final = trace["rotate_warned_lead"]
        require(len(final) == 3 and final == tuple(pool.index(c) for c in scope["ranked"]), "count")
        return trace, scope["rotated"], state.reviewed.get(target.mint)

    recovered, rotations, last = case()
    peer, peer_rotations, _ = case(warned=1)
    require(list(recovered.values()) == [(0, 1, 2, 3), (0, 1, 2), (0, 1, 2), (3, 1, 2)], recovered)
    require(list(peer.values()) == [*list(recovered.values())[:3], (0, 3, 2)], peer)
    require(rotations == peer_rotations == 1 and last == 19, "counts or saved recency")
    frozen, _, _ = case(newer=False)
    require(frozen["_rotate"] == (1, 2, 3), "unchanged timestamp")
    for options in [dict(warned=None), dict(protected=True), dict(gap=None),
                    dict(gap=10), dict(identity_change=True)]:
        rows, replacements, _ = case(**options)
        require(rows["rotate_warned_lead"][0] == 0 and replacements == 0, options)
    for options in [dict(other_pair=True), dict(gap=9), dict(history=market), dict(history=single)]:
        rows, replacements, _ = case(**options)
        require(0 not in rows["rotate_warned_lead"] and replacements == 1, options)
    return {"synthetic_cases": 12, "shortlisted": 3, "warning_replacements": 1,
            "identical_counts_different_members": True, "first_difference": "rotate_warned_lead",
            "fresh_sales": 0}


if __name__ == "__main__":
    print(check())
