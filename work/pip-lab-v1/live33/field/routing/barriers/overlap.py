"""Sharp within-cycle bounds from public counts. No inferred row pairing."""

from itertools import product
import json
from pathlib import Path
from runpy import run_path


def _bounds(n, *sizes):
    # The union of the complements is at most the sum of their sizes.
    return [max(0, sum(sizes) - (len(sizes)-1)*n), min(sizes)]


def check_packet(screens):
    """Sum per-cycle bounds, including repeated candidates as separate reviews."""
    if type(screens) is not list or not screens:
        raise AssertionError("Missing screen receipts")
    totals = dict(candidates=0, safety=0, migration_yes=0, rug_non_yes=0)
    bounds = {k: [0, 0] for k in ("safety_migration", "safety_rug_non_yes",
                                  "migration_rug_non_yes", "all_three")}
    seen = set()
    for screen in screens:
        cycle = screen["cycle"]
        n, votes = screen["counts"]["candidates"], screen["row_counts"]
        s = screen["label_totals"].get("safety", 0)
        if type(votes) is not dict:
            raise AssertionError("Missing vote counts object")
        if n == 0 and not votes:
            matched = m = yes = 0
        else:
            matched, m, yes = (votes.get(k) for k in ("matched", "MIGRATION", "RUG_GUARD"))
        if (type(cycle) is not int or cycle in seen or type(n) is not int or n < 0
                or type(matched) is not int or matched != n
                or any(type(x) is not int or not 0 <= x <= n for x in (s, m, yes))):
            raise AssertionError("Missing, repeated or inconsistent candidate groups")
        seen.add(cycle)
        r = n-yes
        for key, size in zip(totals, (n, s, m, r), strict=True):
            totals[key] += size
        for key, sizes in zip(bounds, ((s, m), (s, r), (m, r), (s, m, r)), strict=True):
            lo, hi = _bounds(n, *sizes)
            bounds[key][0] += lo
            bounds[key][1] += hi
    return dict(cycles=len(seen), **totals, bounds=bounds)


def boundaries():
    empty = dict(cycle=1, counts={"candidates": 0}, label_totals={}, row_counts={})
    observed = check_packet([empty])
    if observed["cycles"] != 1 or any(v != [0, 0] for v in observed["bounds"].values()):
        raise AssertionError("An empty receipt must contribute one cycle and no candidates")
    full = {"matched": 1, "MIGRATION": 1, "RUG_GUARD": 0}
    for key in full:
        partial = {k: v for k, v in full.items() if k != key}
        try:
            check_packet([dict(cycle=2, counts={"candidates": 1}, label_totals={"safety": 1},
                               row_counts=partial)])
        except AssertionError:
            continue
        raise AssertionError("Missing positive-cycle key accepted: " + key)
    return dict(empty_preserved=1, missing_rejected=len(full))


def check():
    boundaries()
    first = run_path(str(Path(__file__).with_name("first.py")))
    screen = json.loads(first["read"](first["RECEIPTS"] / "screens/17738.json", first["SCREEN_PIN"]))
    result = check_packet([screen])
    if result["bounds"]["all_three"] != [3, 3]:
        raise AssertionError("First-screen intersection changed")
    # Three sets with two members each can overlap on zero, one or two rows.
    # Enumerate all 27 possibilities independently to challenge the bound.
    pairs = ({0, 1}, {0, 2}, {1, 2})
    possible = sorted({len(s & m & r) for s, m, r in product(pairs, repeat=3)})
    if possible != [0, 1, 2] or _bounds(3, 2, 2, 2) != [possible[0], possible[-1]]:
        raise AssertionError("Synthetic ambiguity lost")
    return dict(first=result, synthetic_triple_values=possible)
