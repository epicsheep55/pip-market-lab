"""Closed-list upper bound independent of the operator's edge and outcome fields."""
from hashlib import sha256
import json


NORMALIZED = "90bd04c98b8a5a68748f44a457589195346bdedca8463a5fd73b3b00c6e5328a"


def require(ok, name):
    if not ok:
        raise ValueError(name)


def matching(options):
    # Enumerate every reachable set of new ordinals. A screen can add at
    # most one, and a previously matched ordinal contributes no extra gain.
    sets = {frozenset()}
    for coins in options:
        additions = {taken | {coin} for taken in sets for coin in coins if coin not in taken}
        sets.update(additions)
    return max(map(len, sets))


def proof(envelope):
    encoded = json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    require(sha256(encoded).hexdigest() == NORMALIZED, "closed record changed")
    screens = envelope["events"]
    require(len(screens) == 12 and envelope["halt"] is None, "missing screen")
    baseline = {coin for e in screens for coin in e["baseline"]}
    possible, relaxed = [], []
    history, protected, observed, outsiders = set(), set(), set(), set()
    outsider_at, repeats_at, partial = [], [], []
    missing_prices = 0
    for i, e in enumerate(screens, 1):
        h = e["health"]
        require(i == e["position"] == h["position"] and e["start_us"] <= e["finish_us"], "order")
        if i > 1:
            require(screens[i-2]["finish_us"] < e["start_us"], "overlap")
        require(e["state"] == h["state"] and h["state"] in ("partial", "selected"), "coverage")
        if h["state"] == "partial":
            partial.append(i)
        missing_prices += h["leads"] - h["priced"]
        rows = {r["coin"]: r for r in e["rows"]}
        require(len(rows) == len(e["rows"]) and all(type(k) is int and k > 0 for k in rows), "coin")
        require(all(type(r["pool"]) is int and r["pool"] > 0 for r in rows.values()), "pool")
        observed.update(rows)
        chosen = e["baseline"]
        require(len(set(chosen)) == len(chosen) == 3 and set(chosen) <= rows.keys(), "baseline")
        # A deliberately wider graph omits pool, top tier, readiness, surge
        # and direction checks. The impossibility proof needs none of them.
        outside = {c for c, r in rows.items() if c not in baseline and r["tier"] >= 1}
        repeats = set(chosen[1:]) & history
        relaxed.append(outside if repeats else set())
        outsiders.update(outside)
        if outside:
            outsider_at.append(i)
        if repeats:
            repeats_at.append(i)
        # Additional necessary restrictions can only remove edges. Persist
        # protections using original selections only, never the overlay.
        protected.update(c for c in chosen if rows[c]["ready"] or rows[c]["surge"]
                         or rows[c]["tier"] >= 2)
        existing_pools = {rows[c]["pool"] for c in chosen}
        possible.append({c for old in repeats - protected for c in outside
                         if rows[c]["valid"] and rows[c]["canonical"]
                         and rows[c]["pool"] not in existing_pools
                         and rows[c]["tier"] >= rows[old]["tier"]
                         and (not rows[old]["direct"] or rows[c]["direct"])})
        history.update(chosen)
    # No change preserves every original and attains zero. Even the wider
    # graph has no edge, so no numeric assumption about the top tier matters.
    broad, narrow = matching(relaxed), matching(possible)
    require(broad == narrow == 0 and not set(outsider_at).intersection(repeats_at), "positive bound")
    require(matching([{1}, {1}]) == 1 and matching([{1, 2}, {1}]) == 2, "matching controls")
    # Compare actual retained choices only after bounding the original lists.
    unchanged = sum(e["baseline"] == e["chosen"] for e in screens)
    retained = {c for e in screens for c in e["chosen"]}
    require(unchanged == 12 and retained == baseline, "overlay discrepancy")
    return dict(known=len(screens), missing=12-len(screens), partial=len(partial),
                full_source=len(screens)-len(partial), full_source_result=None,
                lead_price_gap_appearances=missing_prices, input_rows=sum(len(e["rows"]) for e in screens),
                distinct_input_coins=len(observed), original_appearances=sum(len(e["baseline"]) for e in screens),
                distinct_original=len(baseline), distinct_retained=len(retained), unchanged_screens=unchanged,
                outside_at_least_tier_one=len(outsiders), qualifying_tier_outside_positions=outsider_at,
                nonleader_repeat_positions=repeats_at, relaxed_bound=broad, maximum_net_additions=narrow,
                lost_originals=len(baseline-retained), actual_net=len(retained)-len(baseline),
                decision="Two net additions were impossible on the retained lists.",
                disproof="No screen offered both a nonleader repeat and a tier-one-or-better coin outside the eventual baseline. Even relaxing the other protections yields zero.",
                limit="All screens had partial source coverage. The lead-to-price gaps are appearances, not distinct opportunities. There is no complete-source estimate or independent market-wide success rate.",
                credit_added=0, verified_trades=0, live_authority=False)
