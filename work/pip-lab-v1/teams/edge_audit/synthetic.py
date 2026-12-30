"""Synthetic controls frozen before reading PIP-50 production code."""
from copy import deepcopy
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from itertools import product
import json
import math
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

assert __debug__ and sys.version_info[:2] == (3, 12)
ROOT = Path(__file__).resolve().parent
O = SimpleNamespace(**run_path(str(ROOT / "oracle.py")))
ALL = O.EIGHT | O.OPTIONAL


def row(at, n, group="s", *, time=None, price=100, votes=None, approved=False, valid=True, pair="a"):
    if votes is None:
        votes = O.SEVEN if group.startswith("s") else set()
    return dict(pool=(group, pair, "q", "d", "p"), at=at, time=at if time is None else time, price=float(price),
                history=valid, cycle=n, yes=set(votes), approved=approved)


def leg(key="s", cycle=1, base=60, stop=960, secondary=None, ratio=1.05, anchor=0):
    records = [row(anchor, cycle, key)]
    if base is not None:
        records += [row(base, cycle + 10, key)]
    if stop is not None:
        records += [row(stop, cycle + 20, key, price=100 * ratio)]
    if secondary is not None:
        records += [row(secondary, cycle + 30, key, price=105)]
    return records


def check_membership():
    cases = [
        row(-1, 1, "ignored"), row(0, 2), row(1, 2, "s2"),
        row(2, 2, "w", votes=O.VETO), row(3, 2, "w2"), row(4, 3, "w", votes=ALL),
        row(90, 10, "s3", time=0), row(90.01, 11, "s4", time=0), row(100, 12, "s5", time=101),
        row(110, 15, "s6", valid=False), row(120, 16, "s7", price=0),
        row(200, 19, "s8"), row(205, 19, "s8", pair="b"), row(3299.99, 30, "s9"),
        row(3300, 31, "s10"), row(7200, 35, "ignored2")]
    clean, groups, pairs, info = O.prepare(cases[::-1], 0, 7200)
    assert (len(groups["strong"]), len(groups["other"]), len(groups["other_veto"])) == (4, 2, 1)
    assert (info["duplicate_rows"], info["suppressed_strong"], info["ineligible_rows"]) == (2, 1, 4)
    assert len(pairs) == 1 and [r.key[0] for r in pairs[2]] == ["s", "w"]
    votes = O.evaluate([row(0, 1, "ten", votes=ALL - {"MACRO_CHIEF", "RUG_GUARD"}),
                        row(1, 1, "s", votes=O.EIGHT), row(2, 2, "s2", votes=O.EIGHT | {"X_SENTIMENT", "TG_SCANNER"})])
    assert votes["groups"]["other"]["raw_ten"] == 1 and votes["groups"]["other"]["all_required_and_ten"] == 0
    assert votes["groups"]["strong"]["mandatory_eight"] == 2 and votes["groups"]["strong"]["approvals"] == 0
    assert O.evaluate([row(i, i + 1) for i in range(0, 7200, 180)])["info"]["gap_seconds"] == 180
    assert O.evaluate([row(i if i != 180 else 180.001, i + 1) for i in range(0, 7200, 180)])["info"]["gap_seconds"] == 181
    return dict(first_strong=4, first_other=2, paired_starts=1, suppressed_later_strong=1,
                repeated_cycle_asset=2, ineligible=4, exact_gap=180, slightly_over_rounded_gap=181)


def get_path(raw):
    reviews = [O.review(v) for v in raw]
    return O.path(reviews[0], [q for q in reviews if q])


def challenge_clock():
    cases = 0
    firsts = (59.999, 60, 60.001, 479.999, 480, 480.001)
    for kind, (low, high) in O.HORIZONS.items():
        for first, delta, lag in product(firsts, (low - .001, low, low + .001, high - .001, high, high + .001), (0, 90)):
            # Integer milliseconds keep fixture construction independent of float addition artifacts.
            a = 100000
            b = a + round(first * 1000)
            c = b + round(delta * 1000)
            items = [row(100, 1, time=10), row((b + 1000 * lag) / 1000, 2, time=b / 1000),
                     row((c + 1000 * lag) / 1000, 3, time=c / 1000)]
            p = get_path(items)
            assert (p["base"] is not None) == (60 <= first <= 480)
            assert (p[kind] is not None) == (60 <= first <= 480 and low <= delta <= high)
            cases += 1
    # First eligible decision controls, even when a later decision has an earlier price time.
    p = get_path([row(0, 1), row(120, 2, time=120), row(130, 3, time=65), row(965, 4)])
    assert p["base"].stamp == 120 and p["early"] is None
    p = get_path([row(0, 10), row(60, 9), row(120, 11), row(1020, 10), row(1500, 12), row(1550, 13)])
    assert p["base"].clock == 120 and p["early"].clock == 1500
    p = get_path([row(0, 1), row(60, 2), row(960, 3, "s", pair="other"), row(2760, 4)])
    assert p["early"] is None and p["late"].stamp == 2760
    p = get_path([row(0, 1), row(60, 2), row(1000, 4), row(1000, 3)])
    assert p["early"].cycle == 3
    p = get_path([row(0, 1), row(60, 2), row(1000, 4, price=91), row(1001, 5, price=120)])
    assert p["early"].mark == 91
    return {"boundary_combinations": cases, "chronological_selection_controls": 5}


def challenge_missing():
    rows = []
    # One joint win, loss and tie. Missing strong only, other only and both.
    for i, (left, right) in enumerate(((1.05, 1.02), (.91, .99), (1., 1.), (None, 1.), (1., None), (None, None))):
        for name, ratio in (("s", left), ("w", right)):
            baseline = None if i == 5 else 60
            rows.extend(leg(name + str(i), 1 + i, base=baseline, stop=960 if ratio else None,
                            ratio=ratio or 1., secondary=2760 if baseline else None))
    result = O.evaluate(rows)
    pair = result["pairs"]["early"]
    strong = result["groups"]["strong"]["early"]
    assert [pair[i] for i in ("starts", "observed", "missing", "wins", "ties", "losses",
                              "worst_losses", "no_strong", "no_other", "neither")] == [6, 3, 3, 1, 1, 1, 4, 1, 1, 1]
    assert pair["base"]["both"] == 5 and pair["early"]["both"] == 3
    assert strong["stress"]["all_fail"] == 1 and strong["stress"]["all_pass"] == 3
    assert strong["missing_baseline"] == strong["missing_endpoint"] == 1
    assert result["pairs"]["late"]["observed"] == 5
    for sample in ([], [row(0, 1)], [row(0, 1), row(70, 2)]):
        photo = O.evaluate(sample)["groups"]["strong"]["early"]
        assert photo["median_ppm"] is None and photo["stress"]["observed_rate"] is None
    return dict(matched=6, joint=3, wins=1, losses=1, ties=1, missing=3, worst_losses=4,
                strong_stress_pass_interval=[1, 3], secondary_joint=5)


def challenge_costs():
    cases = 0
    for name, rate, fixed in (("standard", 2, 3100), ("stress", 5, 6200)):
        threshold = O.LIMITS[name]
        assert 620000 * threshold * F(1000 - rate, 1000)**2 == 620000 + 2 * fixed + 1
        for difference in [F(-1, 10**19), F(0), F(1, 10**19)]:
            assert O.paid(threshold + difference, name) == (difference >= 0)
            cases += 1
        # Exercise the same boundary using two exactly representable integer-valued prices.
        for shift in (-1, 0, 1):
            p = get_path([row(0, 1), row(60, 2, price=threshold.denominator),
                          row(960, 3, price=threshold.numerator + shift)])
            assert O.moves([p], "early")[name]["observed_pass"] == int(shift >= 0)
            cases += 1
        with localcontext() as context:
            context.prec = 80
            for n in range(950000, 1080001, 17):
                cash = D(620000) * D(n) / D(1000000) * (1 - D(rate) / 1000)**2
                assert O.paid(F(n, 1000000), name) == (int(cash) > 620000 + 2 * fixed)
                cases += 1
    assert O.ppm(F(99999999, 100000000)) == -1 and O.ppm(F(100000001, 100000000)) == 0
    assert O.mid([-5, -1, 0, 2]) == F(-1, 2)
    tiny = O.evaluate(leg(ratio=1.0000001) + leg("w", ratio=1.00000001))
    assert tiny["pairs"]["early"]["wins"] == 1
    assert all(tiny["groups"][k]["early"]["median_ppm"] == 0 for k in ("strong", "other"))
    return {"exact_cost_cases": cases, "min_standard_ratio": str(O.LIMITS["standard"]),
            "min_stress_ratio": str(O.LIMITS["stress"]), "sub_ppm_win": True, "negative_sub_ppm_floor": -1}


def bias():
    # The latent mark path is identical for both pools. Only the observed visit times differ.
    def path_for(key, early):
        return leg(key, base=60 if early else 480, stop=960 if early else 1980, ratio=1.1 if early else .9)
    a = O.evaluate(path_for("s", True) + path_for("w", False))["pairs"]["early"]
    b = O.evaluate(path_for("s", False) + path_for("w", True))["pairs"]["early"]
    assert a["wins"] == b["losses"] == 1
    assert a["base"]["median"] == 420 and a["early"]["median"] == 1020
    controls = leg("s", ratio=1.) + leg("w1", ratio=.9) + leg("w2", ratio=1.1)
    before = O.evaluate(controls)
    # Same pool, same price timestamp, different later quote. Retrospective exclusion alters the control.
    after = O.evaluate(controls + [row(965, 50, "w1", time=960, price=92)])
    assert before["pairs"]["early"]["wins"] == after["pairs"]["early"]["losses"] == 1
    assert after["info"]["paired_affected"] == 1 and after["info"]["lost_pair_cycles"] == 0
    assert after["info"]["conflicted_pools"] == 1
    exact = O.evaluate(leg() + leg("w", base=180, stop=1080))["pairs"]["early"]
    assert exact["base"]["gt120"] == exact["early"]["gt120"] == 0
    adversarial = leg() + leg("w", ratio=.95)
    for j in (2, 3):
        adversarial += leg(f"s{j}", cycle=j, stop=None) + leg(f"w{j}", cycle=j)
    p = O.evaluate(adversarial)["pairs"]["early"]
    assert (p["observed"], p["wins"], p["worst_losses"]) == (1, 1, 2)
    return {"common_path_schedule_flip": True, "base_skew_s": 420, "endpoint_skew_s": 1020,
            "conflict_changed_pair_without_changing_count": True,
            "one_of_one_complete_wins_only_one_of_three_if_missing_fail": True}


def gates():
    template = dict(strong=10, pairs=6, strong_known=8, pair_known=5, stress=5, wins=3,
                    integrity=True, gap=180, conflict=0)
    periods = [dict(template) for _ in range(10)]
    for i in (0, 5):
        periods[i].update(stress=6, wins=4, pair_known=4)
    assert not O.requirements(periods)
    rejected = 0
    for position in (0, 5):
        for field, val, why in [("strong", 9, "strong size"), ("pairs", 5, "pair size"),
                                ("strong_known", 7, "strong coverage"), ("pair_known", 4, "pair coverage"),
                                ("stress", 5, "stress majority"), ("wins", 3, "win majority"),
                                ("gap", 181, "absence"), ("integrity", False, "integrity"),
                                ("conflict", 1, "conflict"), ("strong", 0, "no strong")]:
            modified = deepcopy(periods)
            slot = position + int(field == "pair_known")
            modified[slot][field] = val
            if field == "strong" and val == 0:
                modified[slot].update(pairs=0, strong_known=0, pair_known=0, stress=0, wins=0)
            assert why in {k for _, k in O.requirements(modified)}
            rejected += 1
    return {"gate_cases_rejected": rejected, "inclusive_coverage": "4/5", "minimum_stress": "26/50",
            "minimum_wins": "16/30"}


if __name__ == "__main__":
    print(json.dumps(dict(scope="Pre-code synthetic controls only", membership=check_membership(),
                          chronology=challenge_clock(), missing=challenge_missing(), costs=challenge_costs(),
                          bias=bias(), gates=gates()), sort_keys=True, indent=2))
