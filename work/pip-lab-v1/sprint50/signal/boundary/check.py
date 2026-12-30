"""Independent integer reconstruction. No voter, planner or harness imports."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
RUG, MACRO = "RUG_GUARD", "MACRO_CHIEF"
W, V, P, D = "WHALE_TRACKER", "VOLUME_ANALYST", "X_SENTIMENT", "TG_SCANNER"
OPTIONAL = {W, V, P, D}
MANDATORY = {RUG, MACRO, "MIGRATION", "DEV_WATCHER", "LIQUIDITY_WARDEN",
             "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
PAIR = {MACRO, "LIQUIDITY_WARDEN", "SNIPER_EXEC", "EXIT_MANAGER"}
SHOCKS = {
    "intact": set(),
    "sale_missing": {RUG},
    "macro_missing": {MACRO},
    "migration_missing": {"MIGRATION"},
    "migration_failed": {"MIGRATION", MACRO},
    "flow_missing": {W, V, RUG},
    "foreign_size": PAIR,
    "quote_incomplete": PAIR,
}
BY_DEPTH = {30000: 400000, 50000: 600000, 100000: 800000}


def check():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Use Python 3.12 -B -I -S")
    table = HERE / "Ballots.csv"
    universe = set(product(BY_DEPTH, (749, 750), (2249, 2250), (10450, 10000), (90, 100), SHOCKS))
    winners = defaultdict(set)
    totals = defaultdict(Counter)
    with table.open(encoding="ascii", newline="") as f:
        for row in csv.DictReader(f):
            d, net, vol, p, h = (int(row[k]) for k in
                                 ("depth", "whale_net", "volume", "first_price_1e4", "mid_depth_pct"))
            case = row["case"]
            universe.remove((d, net, vol, p, h, case))
            amount = BY_DEPTH[d]
            assert int(row["target"]) == amount
            assert int(row["entry"]) == (500000 if case == "foreign_size" else amount)
            assert int(row["gas_each"]) == 3000 and int(row["minimum_return"]) == amount * 98 // 100
            assert 100 * (int(row["minimum_return"]) - 6000) >= amount * 95
            # Square the positive price-adjusted depth inequality to avoid float rounding.
            evidence = {
                W: net >= 750,
                V: 2 * vol >= 3 * 1500,
                P: p < 10475 < 10500 and 101 * p <= 100 * 10500 <= 112 * p,
                D: h*h*p >= 95*95*10475 and 100*100*p >= 95*95*10500,
            }
            failed = {key for key, ok in evidence.items() if not ok} | SHOCKS[case]
            vetoes = failed & {RUG, MACRO}
            tally = len(failed) <= 2 and not vetoes
            strength = tally and not failed & MANDATORY
            assert row["no"].split() == sorted(failed), row
            assert row["vetoes"].split() == sorted(vetoes), row
            yes = int(row["yes"])
            assert (yes, int(row["tally"]), int(row["strength"])) == (12-len(failed), tally, strength)
            if strength:
                winners[amount].add(frozenset(OPTIONAL - failed))
            t = totals[case]
            t.update(rows=1, tally=int(tally), strength=int(strength), exact_ten=int(yes == 10),
                     ten_or_more=int(yes >= 10), vetoed=int(bool(vetoes)))
            t["max_yes"] = max(t["max_yes"], yes)
            t["min_yes"] = min(t.get("min_yes", 12), yes)
    assert not universe and set(winners) == set(BY_DEPTH.values())
    pairs = {frozenset(pair) for pair in combinations(OPTIONAL, 2)}
    for sets in winners.values():
        minimal = {s for s in sets if not any(o < s for o in sets)}
        assert minimal == pairs and len(sets) == 11
    return dict(synthetic_only=True, market_observations=0, qualified_sales=0,
                source_sha256=sha256(table.read_bytes()).hexdigest(),
                tested_principals_micro_usdc=sorted(winners),
                mandatory_roles=sorted(MANDATORY),
                minimal_optional_sets_each_size=sorted(sorted(pair) for pair in pairs),
                counts_across_three_sizes=dict(totals))


if __name__ == "__main__":
    summary = json.dumps(check(), indent=2, sort_keys=True) + "\n"
    dest = HERE / "Checked.json"
    if dest.exists():
        assert dest.read_bytes() == summary.encode("ascii"), "Preserve previous results"
    else:
        with dest.open("xb") as out:
            out.write(summary.encode("ascii"))
    print(summary, end="")
