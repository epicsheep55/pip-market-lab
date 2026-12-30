"""Offline projection checks for the fixed discovery stream. No provider imports."""
from __future__ import annotations

import ast
from collections import Counter
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

FIXED = Path(__file__).resolve().parents[3]
COVERAGE = FIXED / "operator/coverage"
PIN = "2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5"


def read(path, digest):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, path.name
    return raw


def predicates():
    read(COVERAGE / "headroom.py", "5df83150d7e18ecb2cfb178b977c2431a9ee294557dc2f5c3859a0e519a2b372")
    read(COVERAGE / "allocation.py", "d2d62f33e7cf57c0fefaa1fa86dff97ac573dc01d9067a7668674f7bc80562d3")
    read(FIXED / "opportunity/discovery/discover.py", "97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c")
    manifest = json.loads(read(FIXED / "operator/trial02.json",
                               "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"))
    # Synthetic IDs represent valid keys. Canonical membership is a controlled input.
    env = dict(USDC="usd", WSOL="sol", SKIP=set(), mint_address=bool, Decimal=Decimal,
               localcontext=localcontext, canonical_pump_address=lambda c: c.canonical)
    parts = {
        "core/models.py": "MAX_AGE",
        "agents/common.py": "number fresh",
        "agents/market.py": "ENTRY_READY entry_signal turnover_multiple",
        "agents/proof.py": "count",
        "data/review_memory.py": "directional_counts measured_surge",
        "data/feeds.py": "_count _watch_snapshot _active_total _active_pool _entry_hint _flow_tier _directional _flow_lead",
    }
    for name, selected in parts.items():
        tree = ast.parse(read(FIXED / "operator/trial02" / name, manifest[name]))
        names = selected.split()
        body = [n for n in tree.body if getattr(n, "name", "") in names or
                isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in names]
        assert len(body) == len(names)
        exec(compile(ast.Module(body=body, type_ignores=[]), name, "exec"), env)
    return env


def challenge(g, signatures):
    # Keep every exposed flag identical while changing an unrecorded input.
    def project(canonical, direct, change, depth):
        c = SimpleNamespace(source="live", mint="asset", pair="pool", dex_id="pumpswap",
                quote_mint="usd" if direct else "sol", canonical=canonical, observed_at=1000.,
                price=1., closes=(.97,.98,1.), change_5m=change, age_minutes=60,
                liquidity_usd=depth, volume_5m=2000, volume_windows=0, volume_median_5m=None,
                buys_5m=12, sells_5m=8)
        ready = g["entry_signal"](c)[0] == g["ENTRY_READY"]
        tier = g["_flow_tier"](c, 1000.)
        assert bool(tier) == g["_entry_hint"](c, 1000.) and not g["measured_surge"](c)
        return (canonical, direct, ready, tier), g["_active_pool"](c, 1000.)

    for signature in signatures:
        canonical, direct, ready, tier = signature
        assert tier == 0
        change = 5 if ready else 26
        a = project(canonical, direct, change, None)
        b = project(canonical, direct, change, 24_999)
        assert a == b == (signature, False)
        good, passes = project(canonical, direct, change, 25_000)
        assert passes
        if ready and canonical:
            assert good[:3] == signature[:3] and good[3] > 0
        else:
            assert good == signature
    return len(signatures)


def verify():
    data = json.loads(read(COVERAGE / "first/Discovery.json", PIN))
    assert data["halt"] is None and not data["issues"] and not data["rejections"]
    assert data["http"] == {k+"_200": v for k, v in data["activity"].items()}
    assert len(data["events"]) == 12
    seen, protected, signatures = set(), set(), set()
    first_hint, first_failure, selected_pairs = {}, {}, set()
    screens, total = [], Counter()
    for p, event in enumerate(data["events"], 1):
        h, rows, base = event["health"], event["rows"], event["baseline"]
        assert h["position"] == event["position"] == p
        assert h["state"] == event["state"] == "partial"
        assert h["quote_1"] == h["quote_2"] == "partial" and h["quote_3"] == "ok"
        assert h["expired"] == h["invalid"] == h["watch_ids"] == 0
        assert h["ranked"] == h["selected"] == len(set(base)) == len(base) == 3
        assert event["chosen"] == base and event["edges"] == 0
        idx = {r["coin"]: r for r in rows}
        assert len(idx) == len({r["pool"] for r in rows}) == len(rows)
        assert all(r["valid"] and not r["surge"] and r["tier"] in (0, 1, 2) for r in rows)
        fresh = h["priced"] - h["expired"]
        # Discover.rank uses the full list only when fewer than three are supported.
        assert 3 <= len(rows) < fresh <= h["leads"]
        selected = [idx[k] for k in base]
        hinted = [r for r in rows if r["tier"] > 0]
        assert all(r["canonical"] and not r["direct"] for r in hinted)
        assert all(r in hinted for r in selected)
        off = [r for r in hinted if r["coin"] not in base]
        zero = [r for r in rows if not r["tier"]]
        failed = [r for r in zero if r["canonical"] and r["ready"]]
        signatures.update((r["canonical"],r["direct"],r["ready"],0) for r in zero)
        selected_pairs.update((r["coin"], r["pool"]) for r in selected)
        for r in hinted:
            first_hint.setdefault((r["coin"], r["pool"]), p)
        for r in failed:
            first_failure.setdefault((r["coin"], r["pool"]), p)

        def guard(r):
            return r["ready"] or r["surge"] or r["tier"] == 3

        repeats = [r for r in selected[1:] if r["coin"] in seen]
        replaceable = [r for r in repeats if r["coin"] not in protected and not guard(r)]
        # Deliberately ignore the candidate-history restriction for this upper bound.
        fit = [r for r in off if any(r["tier"] >= slot["tier"] and
                                    (r["direct"] or not slot["direct"]) for slot in replaceable)]
        if replaceable:
            assert p == 7 and replaceable == [selected[1]] and selected[1]["tier"] == 2
            assert [r["tier"] for r in off] == [1, 1]
        counts = dict(requested=h["leads"], unpriced=h["leads"]-fresh, fresh=fresh,
                      unsupported=fresh-len(rows), supported=len(rows),
                      canonical=sum(r["canonical"] for r in rows),
                      hint=len(hinted), no_hint=len(zero), active_min=len(hinted),
                      active_max=len(rows)-len(failed), failed_active=len(failed),
                      active_unknown=len(zero)-len(failed), off_hint=len(off),
                      off_hint_ready=sum(r["ready"] for r in off),
                      off_tier_one=sum(r["tier"] == 1 for r in off), off_tier_two=sum(r["tier"] == 2 for r in off),
                      trailing_repeats=len(repeats), replaceable=len(replaceable), tier_fit=len(fit))
        screens.append(dict(position=p, **counts))
        total.update(counts)
        seen.update(base)
        protected.update(r["coin"] for r in selected if guard(r))

    assert total["requested"] == total["unpriced"] + total["fresh"] == 781
    assert total["fresh"] == total["unsupported"] + total["supported"] == 748
    assert total["supported"] == total["active_min"] + total["failed_active"] + total["active_unknown"] == 526
    assert (total["active_min"], total["active_max"], total["failed_active"]) == (73, 477, 49)
    assert total["off_hint"] == total["off_tier_one"] + total["off_tier_two"] == 37
    assert (total["trailing_repeats"], total["replaceable"], total["tier_fit"]) == (13,1,0)
    # Start once at the first documented failure per pair, conditional on no earlier hint.
    initial = {k:p for k,p in first_failure.items() if k not in first_hint or p < first_hint[k]}
    transitions = sorted((p,first_hint[k]) for k,p in initial.items() if k in first_hint)
    assert selected_pairs <= first_hint.keys() and len(seen) == len(selected_pairs)
    assert (len(first_hint),len(selected_pairs),len(first_failure),len(initial)) == (13,12,12,11)
    assert transitions == [(5,10)] and len(first_hint.keys() & first_failure.keys()) == 2
    assert all(k[0] in data["events"][first_hint[k]-1]["baseline"] for k in initial if k in first_hint)
    hinted_coins = {k[0] for k in first_hint}
    assert len(hinted_coins) == len(first_hint)
    distinct = dict(hinted_coins=len(hinted_coins), selected_coins=len(seen),
                    hinted_pairs=len(first_hint), selected_pairs=len(selected_pairs),
                    failed_active_pairs=len(first_failure), failed_before_any_hint=len(initial),
                    later_hint_pairs=len(transitions), first_failure_then_hint=[list(t) for t in transitions])
    return dict(totals=dict(total), screens=screens, distinct=distinct,
                zero_signatures=challenge(predicates(), signatures))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
