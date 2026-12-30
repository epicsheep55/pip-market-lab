"""Cross-check the sealed oracle with PIP-50 code using generated data only."""
import ast
import collections
from copy import deepcopy
from fractions import Fraction as F
import hashlib
import itertools
import json
from pathlib import Path
import random
from runpy import run_path
import sys
from types import SimpleNamespace

assert __debug__ and sys.version_info[:2] == (3, 12)
HOME = Path(__file__).resolve().parent
EDGE = HOME.parents[1] / "edge"
SEAL = "16ea426248e1f623109f38065c3fadcfcb40a2316637896258113700969f7a0e"
SOURCES = {
    "counts.py": "36f263fef561c66961f6e970763b6dc513d2ab3fdd82276f43e65df34f4cf76a",
    "record.py": "d5c88d0a4bca3b17df286648bbd37c7e4d481035d8387f3f3230c8b8fc215e6f"
}


def load():
    seal = (HOME / "Seal.json").read_bytes()
    assert hashlib.sha256(seal).hexdigest() == SEAL
    for name, digest in json.loads(seal)["files"].items():
        assert hashlib.sha256((HOME / name).read_bytes()).hexdigest() == digest
    for name, digest in SOURCES.items():
        path = EDGE / name
        assert path == path.resolve() and hashlib.sha256(path.read_bytes()).hexdigest() == digest
    code = SimpleNamespace(**run_path(str(EDGE / "counts.py")))
    # Isolate only the conversion method. A fixture flag replaces the history verifier.
    tree = ast.parse((EDGE / "record.py").read_bytes())
    convert, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "convert"]
    mock = SimpleNamespace(observe=lambda x, seen: {"history_consistent": x["history"]})
    scope = {"collections": collections, "review": mock, "analyse": code.analyse}
    exec(compile(ast.Module([convert], []), "record.py", "exec"), scope)
    return code, scope["convert"]


C, CONVERT = load()
S = SimpleNamespace(**run_path(str(HOME / "synthetic.py")))
O = S.O
V = SimpleNamespace(**run_path(str(HOME / "bounds.py")))
A = V.BASE
TAGS = {"primary": "early", "secondary": "late"}


def epoch(rows):
    return [dict(r, at=A + r["at"], time=A + r["time"] if r["time"] is not None else None) for r in rows]


def simulated(rows, exclusions=None):
    rows = [dict(v, market=v.get("market", True), observed=None,
                 cur={"observed_at": v["time"], "price": v["price"]}) for v in rows]
    return CONVERT(rows, collections.Counter(exclusions or {}), A, A + 7200)


def timing(actual, target):
    assert (actual["available"], actual["over_120"]) == (target["both"], target["gt120"])
    assert actual["median_seconds"] == (None if target["median"] is None else float(target["median"]))


def compare(rows):
    raw = epoch(rows)
    x = simulated(raw)
    y = O.evaluate(raw, A)
    info = y["info"]
    V.verify(x, 0)
    assert x["scanned"] == info["seen"] - info["duplicate_rows"]
    assert x["excluded"].get("duplicate", 0) == info["duplicate_rows"]
    assert x["history_missing"] + x["time_or_price"] == info["ineligible_rows"]
    assert x["conflicted_pools"] == info["conflicted_pools"] and x["conflicted_rows"] == info["conflicted_rows"]
    assert x["eligible"] == info["clean"] and x["max_gap_seconds"] == info["gap_seconds"]
    assert x["pre_conflict"] == dict(starts=info["prior_strong"] + info["prior_other"], strong=info["prior_strong"],
                                     paired=info["prior_pairs"], paired_affected=info["paired_affected"])
    clean, groups, _, _ = O.prepare(raw, A, A + 7200)
    # The operator clarified that a later strong review needs both strictly later clock and cycle.
    # Apply it as a separate calculation, keeping the original total-order oracle unchanged.
    later = sum(any(v.key == start.key and v.strong() and v.cycle > start.cycle and
                    start.clock < v.clock < A + 3300 for v in clean) for start in groups["other"])
    assert x["other_then_strong"] == later
    assert x["pools"] == len({q.key for q in clean})
    for name, oracle_name in (("strong", "strong"), ("other", "other"), ("both_other", "other_veto")):
        group, expected = x[name], y["groups"][oracle_name]
        for report, target in (("starts", "starts"), ("ten_or_more", "raw_ten"),
                               ("all_eight", "mandatory_eight"), ("approved", "approvals")):
            assert group[report] == expected[target]
        assert group["baselines"] == expected["early"]["baselines"]
        for label, horizon in TAGS.items():
            r, q = group[label], expected[horizon]
            for report, target in (("priced", "observed"), ("missing", "missing"),
                                   ("missing_after_baseline", "missing_endpoint"), ("up", "positive"),
                                   ("down", "negative"), ("equal", "equal")):
                assert r[report] == q[target]
            median = r["median_ppm"]
            assert (F(str(median)) if median is not None else None) == q["median_ppm"]
            for charge in O.LIMITS:
                assert r[charge]["cleared"] == q[charge]["observed_pass"]
                n = q["starts"]
                for key, column in (("low", "all_fail"), ("high", "all_pass")):
                    assert r[charge][key] == (q[charge][column] / n if n else None)
    for label, horizon in TAGS.items():
        r, q = x["paired"][label], y["pairs"][horizon]
        assert x["paired"]["starts"] == q["starts"] and r["priced"] == q["observed"]
        assert all(r[k] == q[k] for k in ("wins", "ties", "losses", "missing"))
        assert r["losses_including_missing"] == q["worst_losses"]
        timing(x["paired"]["baseline_gap"], q["base"])
        timing(r["end_gap"], q[horizon])
    return x


def calendar():
    n = 0
    for window, (lo, hi) in O.HORIZONS.items():
        for first, span, lag in itertools.product((59.999, 60, 60.001, 479.999, 480, 480.001),
                                                  (lo - .001, lo, lo + .001, hi - .001, hi, hi + .001), (0, 90)):
            end = round(first + span, 3)
            compare([S.row(0, 1, time=-90), S.row(first + lag, 2, time=first),
                     S.row(end + lag, 3, time=end)])
            n += 1
    return n


def prices():
    n = 0
    for cost, limit in O.LIMITS.items():
        assert C.hurdle(cost) == limit
        for change in range(-150, 151):
            exact = limit + F(change, 10**22)
            assert O.paid(exact, cost) == C.above(exact, cost)
            n += 1
        for i in range(900000, 1100001, 19):
            exact = F(i, 1_000_000)
            assert O.paid(exact, cost) == C.above(exact, cost)
            n += 1
    for x, y, z in [(1e-300, 1e300, 1e300), (1e-12, 1., 1.0000000000000002),
                    (1e-11, 1., 1.0000000000000004), (1., .9999999, 1.0000001)]:
        rows = []
        for i, value in enumerate((y, z)):
            rows.extend([S.row(0, 1, f"s{i}"), S.row(60, 2, f"s{i}", price=x),
                         S.row(960, 3, f"s{i}", price=value)])
        compare(rows)
    half = 2**60 + 3
    assert F(str(C.midpoint([half, half + 1]))) == F(2 * half + 1, 2)
    return {"fee_comparisons": n, "median_controls": 5}


def custom():
    alternate = S.leg("s", ratio=1) + S.leg("w1", ratio=.9) + S.leg("w2", ratio=1.1)
    changed = compare(alternate + [S.row(965, 50, "w1", time=960, price=92)])
    assert changed["pre_conflict"]["paired_affected"] == 1 and changed["paired"]["primary"]["losses"] == 1
    assert compare(alternate)["paired"]["primary"]["wins"] == 1
    for side in (True, False):
        early, late = ("s", "w") if side else ("w", "s")
        pair = compare(S.leg(early, ratio=1.1) + S.leg(late, base=480, stop=1980, ratio=.9))["paired"]
        assert pair["primary"]["wins"] == int(side)
        assert pair["baseline_gap"]["median_seconds"] == 420 and pair["primary"]["end_gap"]["median_seconds"] == 1020
    exact = compare(S.leg() + S.leg("w", base=180, stop=1080))["paired"]
    assert exact["baseline_gap"]["over_120"] == exact["primary"]["end_gap"]["over_120"] == 0
    one = compare(S.leg() + S.leg("w", base=181, stop=None))["paired"]
    assert one["baseline_gap"]["over_120"] == 1 and not one["primary"]["end_gap"]["available"]
    repeated = compare([S.row(10, 3), S.row(20, 3, pair="b")])
    assert repeated["scanned"] == 0 and not repeated["integrity"]
    rows = [S.row(100, 10, "w"), S.row(100, 11, "w", votes=O.SEVEN)]
    equal = compare(rows)
    assert O.evaluate(epoch(rows), A)["info"]["suppressed_strong"] == 1 and equal["other_then_strong"] == 0
    assert compare([S.row(100, 10, "w"), S.row(101, 9, "w", votes=O.SEVEN)])["other_then_strong"] == 0
    assert compare([S.row(100, 10, "w"), S.row(101, 11, "w", votes=O.SEVEN)])["other_then_strong"] == 1
    compare([S.row(0, 1), S.row(120, 2), S.row(130, 3, time=65), S.row(965, 4)])
    compare([S.row(0, 1), S.row(300, 2, time=None) | {"time": None}, S.row(1100, 3, valid=False)])
    compare([])
    for error in V.EXCLUDED - {"duplicate"}:
        result = simulated(epoch([S.row(20, 1)]), {error: 1})
        assert result["integrity"] == (error in {"other_roster", "reference_or_other"})
        V.verify(result, 0)
    other = simulated([dict(epoch([S.row(0, 1)])[0], market=False)])
    assert not other["scanned"] and other["integrity"]
    return {"later_strict_clock_and_cycle": True, "first_control_replacement": True,
            "common_path_result_reversal": True, "same_time_oracle_addendum": True,
            "exclusion_types": len(V.EXCLUDED), "other_roster_excluded": True}


def panels():
    rng = random.Random(50120)
    totals = collections.Counter()
    for i in range(160):
        rows = []
        for member in range(rng.randint(5, 31)):
            cycle = member // 3 + 1
            t = cycle * 260 + rng.choice((0, .01, 5))
            key = ("s" if member % 3 == 0 else "w") + str(member)
            votes = (rng.choice([O.SEVEN, O.EIGHT, S.ALL]) if key[0] == "s" else
                     rng.choice([O.VETO, set(), S.ALL - {"MACRO_CHIEF"}, O.VETO | O.OPTIONAL]))
            rows.append(S.row(t, cycle, key, votes=votes, approved=votes == S.ALL and i % 7 == 0))
            arrives = t + rng.choice((30, 60, 180, 181, 300, 480, 481))
            stamps = [arrives, arrives + rng.choice((899, 900, 1220, 1500, 1501)),
                      arrives + rng.choice((2699, 2700, 2790, 3300, 3301))]
            for slot, moment in enumerate(stamps):
                if rng.randrange(10) == 0:
                    continue
                age = rng.choice((0, 10, 60, 90, 91))
                quoted = rng.choice((94., 100., 100.00000001, 101.6, 102.5, 103.2, 105.))
                v = S.row(moment + age, 100 + 100 * slot + member, key, time=moment, price=quoted,
                          votes=rng.choice([set(), O.SEVEN, S.ALL]), valid=rng.randrange(40) != 0)
                rows.append(v)
                if rng.randrange(80) == 0:
                    rows.append(dict(v, cycle=600 + 100 * slot + member, price=quoted + 1.))
                if rng.randrange(160) == 0:
                    rows.append(dict(v))
        rng.shuffle(rows)
        x = compare(rows)
        totals.update(panels=1, rows=len(rows), starts=x["starts"], pairs=x["paired"]["starts"],
                      complete_pairs=x["paired"]["primary"]["priced"], conflict_pools=x["conflicted_pools"],
                      affected_pairs=x["pre_conflict"]["paired_affected"])
    return dict(totals)


def dense():
    rng = random.Random(50121)
    counts = collections.Counter()
    for i in range(60):
        records = []
        for j in range(24):
            for role, offset in (("s", 0), ("w", 1)):
                group = role + str(j)
                start = 110 * j + offset
                first = start + rng.randrange(60, 481)
                left = first + rng.randrange(900, 1501)
                right = first + rng.randrange(2700, 3301)
                records.append(S.row(start, 1 + j, group))
                denom = rng.choice((.0001, .001, 1., 1.01, 100.))
                steps = (1., rng.choice((1., 1., 1.0000001, .9999999, 1.04, 1.03, .95)),
                         rng.choice((1., 1.045, 1.05, .94, .99)))
                for n, (t, step) in enumerate(zip((first, left, right), steps)):
                    lag = rng.choice((0, 30, 90))
                    records.append(S.row(t + lag, 1000 + 100 * n + j, group, time=t, price=denom * step))
        rng.shuffle(records)
        out = compare(records)
        counts.update(panels=1, rows=len(records), pairs=out["paired"]["starts"])
        for h in TAGS:
            stats = out["paired"][h]
            assert stats["priced"] == 24
            counts.update({key: stats[key] for key in ("wins", "ties", "losses")})
    return dict(counts)


def positive_control():
    # Full synthetic near-threshold half with 80% primary coverage and strict majorities.
    blocks = []
    for block in range(5):
        rows = [S.row(t, 10000 + t, "filler") for t in range(0, 7200, 180)]
        wins = 4 if block == 0 else 3
        known = 4 if block == 0 else 5
        for j in range(10):
            start = j * 30
            up = 1.045 if j < 5 + int(block == 0) else .99
            rows += S.leg(f"s{j}", cycle=j + 1, anchor=start, base=start + 60,
                          stop=start + 960 if j < 8 else None, ratio=up, secondary=start + 2760)
            if j < 6:
                rival = .95 if j < wins else (up if j == wins else 1.10)
                rows += S.leg(f"w{j}", cycle=j + 1, anchor=start + 1, base=start + 61,
                              stop=start + 961 if j < known else None, ratio=rival, secondary=start + 2761)
        blocks.append(compare(rows))
    got = C.half(blocks)
    assert got == V.half(blocks) and got["all_met"]
    assert (got["strong"], got["matched"], got["priced_strong"], got["priced_pairs"],
            got["stress"], got["wins"]) == (50, 30, 40, 24, 26, 16)
    return {k: v for k, v in got.items() if k not in ("all_met", "tests")}


def alterations():
    valid = compare(S.leg() + S.leg("w", ratio=.99))
    bad = [
        ("history_missing", 1), ("integrity", False), ("max_gap_seconds", 0), ("other_then_strong", 9),
        ("strong.starts", 0), ("strong.no_baseline", 1), ("strong.primary.median_ppm", .5),
        ("strong.primary.stress.low", 0), ("strong.primary.standard.cleared", 0),
        ("strong.primary.stress.priced_share", None), ("strong.secondary.median_ppm", 0),
        ("paired.primary.wins", 0), ("paired.primary.priced_ratio", False),
        ("paired.primary.losses_including_missing", 1), ("paired.primary.end_gap.over_120", 1),
        ("pre_conflict.paired_affected", 1), ("paired.secondary.losses_including_missing", 0),
        ("other.all_eight", 1), ("paired.baseline_gap.available", 0), ("paired.starts", 2)]
    for path, change in bad:
        q = deepcopy(valid)
        parts = path.split(".")
        dst = q
        for k in parts[:-1]:
            dst = dst[k]
        dst[parts[-1]] = change
        try:
            V.verify(q, 0)
        except ValueError:
            continue
        raise AssertionError("undetected " + path)
    return len(bad)


def halves():
    def fixture(i):
        return dict(strong=dict(starts=10, primary=dict(priced=8, stress=dict(cleared=5 + int(i == 0)))),
                    paired=dict(starts=6, primary=dict(priced=4 + int(i > 0), wins=3 + int(i == 0))),
                    max_gap_seconds=180, integrity=True, conflicted_pools=0)
    base = [fixture(i) for i in range(5)]
    assert V.half(base) == C.half(base) and C.half(base)["all_met"]
    tests = 0
    for n, m, h, j, t, u in itertools.product((9, 10, 11), (5, 6, 7), (7, 8, 9), (3, 4, 5), (5, 6), (3, 4)):
        if u > j:
            continue
        x = deepcopy(base)
        x[0]["strong"] = dict(starts=n, primary=dict(priced=h, stress=dict(cleared=t)))
        x[0]["paired"] = dict(starts=m, primary=dict(priced=j, wins=u))
        assert C.half(x) == V.half(x)
        tests += 1
    for field, value in (("integrity", False), ("max_gap_seconds", 181), ("conflicted_pools", 1)):
        x = deepcopy(base)
        x[3][field] = value
        assert C.half(x) == V.half(x) and not C.half(x)["all_met"]
        tests += 1
    return tests + 1


if __name__ == "__main__":
    print(json.dumps(dict(scope="Synthetic only. No operational data", pinned_oracle=SEAL,
                          operator=SOURCES, prices=prices(), chronology=calendar(), special=custom(),
                          generated=panels(), dense=dense(), synthetic_threshold=positive_control(),
                          corrupted_rejected=alterations(), half_cases=halves()),
                     sort_keys=True, indent=2))
