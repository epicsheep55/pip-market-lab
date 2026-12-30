"""Synthetic PIP-56 oracle. Retain the pre-existing independent PIP-50 pair construction."""
from collections import Counter
from hashlib import sha256
import itertools
import json
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

PREVIOUS = Path(__file__).resolve().parent.parent / "edge_audit" / "oracle.py"
assert PREVIOUS == PREVIOUS.resolve()
assert sha256(PREVIOUS.read_bytes()).hexdigest() == "dea094d19a1dac095d69e0704695701377d6d88a351d28fd817b86389a2648eb"
P = SimpleNamespace(**run_path(str(PREVIOUS)))
START = 1798416000
HORIZONS = ("early", "late")
GROUPS = ("all", "both")
FLAGS = ("no_base", "no_end", "aligned", "base_only", "end_only", "both_fail")
DIRECTIONS = ("wins", "ties", "losses")


def trace(rows):
    reviewed, _, slots, _ = P.prepare(rows, START, START + 7200)
    for _, (strong, other) in sorted(slots.items()):
        yield P.path(strong, reviewed), P.path(other, reviewed)


def classify(pair, horizon):
    left, right = pair
    if any(p["base"] is None for p in pair):
        return "no_base", None, False
    shift = abs(left["base"].stamp - right["base"].stamp)
    if any(p[horizon] is None for p in pair):
        return "no_end", None, shift <= 30
    finish = abs(left[horizon].stamp - right[horizon].stamp)
    category = ("aligned", "end_only", "base_only", "both_fail")[2 * (shift > 30) + (finish > 30)]
    delta = left[horizon].mark * right["base"].mark - right[horizon].mark * left["base"].mark
    direction = "ties" if delta == 0 else ("losses" if delta < 0 else "wins")
    return category, direction, shift <= 30


def summarise(cases):
    counts = Counter()
    for status, direction, aligned_start in cases:
        counts["starts"] += 1
        counts[status] += 1
        counts["aligned_start"] += int(aligned_start)
        if direction:
            counts["known"] += 1
            counts["all_" + direction] += 1
            counts[("aligned_" if status == "aligned" else "misaligned_") + direction] += 1
    counts["missing"] = counts["no_base"] + counts["no_end"]
    counts["misaligned"] = sum(counts[k] for k in ("base_only", "end_only", "both_fail"))
    counts["unresolved"] = counts["misaligned"] + counts["missing"]
    counts["wins_min"] = counts["aligned_wins"]
    counts["wins_max"] = counts["aligned_wins"] + counts["unresolved"]
    counts["worst_losses"] = counts["aligned_losses"] + counts["unresolved"]
    assert sum(counts[k] for k in FLAGS) == counts["starts"]
    assert counts["missing"] + counts["known"] == counts["starts"]
    assert counts["aligned"] + counts["misaligned"] == counts["known"]
    return counts


def oracle(rows):
    slots = list(trace(rows))
    cases = {"all": slots, "both": [p for p in slots if not P.VETO - p[1]["start"].votes]}
    return {k: {h: summarise(classify(p, h) for p in cases[k]) for h in HORIZONS} for k in GROUPS}


def item(pool, stamp, cycle, price, yes, lag=0):
    return dict(pool=(pool, "pair", "quote", "venue", "mint"), at=START + stamp + lag,
                time=START + stamp, cycle=cycle, price=float(price), history=True, yes=set(yes), approved=False)


def pair(i=0, base=0, early=0, late=0, *, side=1, veto=True, left_price=105., right_price=100.,
         lag=0, omissions=(), left_late=95., right_late=100., rival="b"):
    result = []
    for j, (name, prices) in enumerate((("a", (100., 100., left_price, left_late)),
                                         (rival, (100., 100., right_price, right_late)))):
        for k, (stamp, diff) in enumerate(zip((0, 300, 1500, 3300), (0, base, early, late))):
            if (j, k) in omissions:
                continue
            clock = stamp + (diff if j == side else 0)
            votes = P.SEVEN if j == 0 else (P.VETO if veto else set())
            result.append(item(f"{name}{i}", clock, 1 + i + 1000 * k, prices[k], votes, lag if j and k else 0))
    return result


def grid():
    for b, e, l, side, veto, lag in itertools.product((29.999, 30, 30.001), (29.999, 30, 30.001),
                                                      (29.999, 30, 30.001), (0, 1), (True, False), (0, 90)):
        yield pair(base=b, early=e, late=l, side=side, veto=veto, lag=lag), (b, e, l, veto)


def missing():
    choices = list(itertools.product((0, 1), (1, 2, 3)))
    for mask in range(1 << len(choices)):
        removed = {x for i, x in enumerate(choices) if mask & (1 << i)}
        yield pair(omissions=removed), removed


def alternatives():
    # A closer time exists later. The original baseline or endpoint must remain fixed.
    base = pair(base=31, side=0)
    base.append(item("b0", 331, 1100, 100., P.VETO))
    endpoint = pair(early=31, side=0)
    endpoint.append(item("b0", 1531, 2200, 90., P.VETO))
    # Original other did not pass both vetoes. A later alternative cannot fill that subgroup.
    voter = pair(veto=False, right_price=110.)
    voter.extend(dict(q, at=q["at"] + 1) for q in pair(rival="c", right_price=90.) if q["pool"][0].startswith("c"))
    absent = pair(omissions={(1, 2)})
    absent.extend(q for q in pair(rival="c") if q["pool"][0].startswith("c"))
    return base, endpoint, voter, absent


def reversals():
    # Both pools share an underlying path. Earlier endpoint 110, later endpoint 90.
    for shift in (30, 31):
        for role in (0, 1):
            rows = pair(base=shift, early=shift, side=role, left_price=110 if role else 90,
                        right_price=90 if role else 110)
            yield rows, shift, role


def run():
    checks = Counter()
    for rows, (b, e, l, veto) in grid():
        results = oracle(rows[::-1])
        for horizon, finish in zip(HORIZONS, (e, l)):
            for group, include in (("all", True), ("both", veto)):
                result = results[group][horizon]
                inside = int(include and max(b, finish) <= 30)
                assert result["aligned"] == inside and result["starts"] == int(include)
                assert result["aligned_wins" if horizon == "early" else "aligned_losses"] == inside
                checks["group_horizon_checks"] += 1
        checks["boundary_schedules"] += 1
    for rows, dropped in missing():
        results = oracle(rows)
        for k, h in enumerate(HORIZONS, start=2):
            absent = bool(dropped & {(0, 1), (1, 1), (0, k), (1, k)})
            assert results["all"][h]["missing"] == int(absent)
            assert results["all"][h]["aligned"] == int(not absent)
        checks["missing_schedules"] += 1
    a, b, c, d = map(oracle, alternatives())
    assert a["all"]["early"]["base_only"] == b["all"]["early"]["end_only"] == 1
    assert c["both"]["early"]["starts"] == 0 and c["all"]["early"]["aligned_losses"] == 1
    assert d["all"]["early"]["missing"] == 1
    for rows, delta, i in reversals():
        z = oracle(rows)["all"]["early"]
        assert z["all_wins"] == i and z["all_losses"] == 1 - i
        assert z["aligned"] == int(delta == 30)
    selection = oracle(pair(0, left_price=95) + pair(1, early=31) + pair(2, base=31))["all"]["early"]
    assert (selection["all_wins"], selection["aligned_wins"], selection["aligned_losses"]) == (2, 0, 1)
    tiny = oracle(pair(left_price=100.0000001, right_price=100.00000001))["all"]["early"]
    assert tiny["aligned_wins"] == 1
    return dict(scope="Synthetic alignment controls only", **checks, replacement_checks=4,
                opposite_winners_at_30_seconds=True, opposite_winners_outside_30_seconds_excluded=True,
                original_wins_in_three=2, retained_wins_in_one=0, positive_sub_ppm_difference_retained=True)


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    print(json.dumps(run(), sort_keys=True, indent=2))
