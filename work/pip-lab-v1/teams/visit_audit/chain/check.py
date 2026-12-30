"""Independent PIP-49 oracle. Synthetic decision fixtures only. No app imports."""
import ast
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, UTC
import hashlib
from itertools import combinations, groupby
import json
from pathlib import Path
import random
from runpy import run_path
import sys
from types import SimpleNamespace

assert sys.version_info[:2] == (3, 12) and __debug__
HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[2] / "return_path"
PIN = "b613c9bf82db783e38825038e8ef40b7cabac04609a8276fcc260023704165fd"
tools = run_path(str(HERE.parent / "challenge.py"))
verify = run_path(str(HERE / "totals.py"))["verify"]
w = tools["w"]
R, _ = tools["locked"]()
A, B = w.PERIODS[1]
REQUIRED = w.SEVEN | {w.HOLDER}
FIELDS = {"starts", "overlap", "reappeared", "first_available", "strict_chain", "any_chain",
          "other_mandatory", "all_history", "actual_pattern", "veto_return", "approval", "pools"}


def get(name):
    path = STUDY / name
    assert path == path.resolve() and not path.is_symlink()
    return path.read_bytes()


def lock():
    encoded = get("Code.json")
    assert w.sha(encoded) == PIN
    info = json.loads(encoded, object_pairs_hook=w.unique)
    assert info["at"] < A
    assert info["files"] == {"scope": w.sha(get("Plan.md")), "visit": w.PIN,
                             "code": {name: w.sha(get(name)) for name in ("measure.py", "test_measure.py")}}
    names = {"subsequent", "series", "strong", "count", "summarize"}
    tree = ast.parse(get("measure.py"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names)
    scope = {"r": R, "Counter": Counter, "defaultdict": defaultdict}
    exec(compile(ast.Module(nodes, []), "measure.py", "exec"), scope)
    return SimpleNamespace(**scope), datetime.fromtimestamp(info["at"], UTC).isoformat()


M, FROZEN = lock()


def review(offset, cycle, prior=(), *, pool=0, asset=None, observed=None, age=0, yes=None, price=1.,
           approved=False, market=True, omit_time=False, lag=0):
    t = A + offset
    key = (asset if asset is not None else pool, pool, "quote", "exchange", "program")
    stamp = A + observed if observed is not None else t - age
    p = dict(pool=key, cycle=cycle, at=t - lag, observed_at=None if omit_time else stamp, price=price,
             depth=2000., audit_at=t - lag, top=20, largest=2, mint_disabled=True, freeze_disabled=True, safe=True)
    past = [q["observed"] for q in prior if q["pool"] == key and 0 <= t - lag - q["at"] <= 3600]
    obj = {"version": "strength-pool-v1",
           "history": {"current": p, "previous": past, "verified": True, "flagged": False}}
    digest = hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(cur=p, observed={**p, "at": t}, pool=key, at=t, cycle=cycle,
                yes=w.SEVEN if yes is None else yes, approved=approved, market=market,
                waiting=set(), digest=digest, flagged=False)


def sequence(*inputs):
    out = []
    for i, entry in enumerate(inputs, start=1):
        dt, kw = entry if isinstance(entry, tuple) else (entry, {})
        out.append(review(dt, i, out, **kw))
    return out


def possible(previous, later):
    delta = later["cur"]["observed_at"] - previous["cur"]["observed_at"]
    return previous["at"] < later["at"] and previous["cycle"] < later["cycle"] and abs(delta - 450) <= 150


def independent_series(anchor, all_reviews):
    pool = anchor["pool"]
    events = sorted((q for q in all_reviews if q["pool"] == pool and q["cycle"] > anchor["cycle"]
                     and 0 < q["at"] - anchor["at"] <= 1200), key=lambda q: (q["at"], q["cycle"]))
    graph = [(i, j) for (i, p), (j, q) in combinations(enumerate(events), 2)
             if possible(anchor, p) and possible(p, q)]
    middle = next((i for i, p in enumerate(events) if possible(anchor, p)), None)
    end = next((j for i, j in graph if i == middle), None)
    result = dict(reappeared=int(len(events) > 0), first_available=int(middle is not None),
                  strict_chain=int(end is not None), any_chain=int(len(graph) > 0))
    if end is not None:
        item = events[end]
        missing = w.ROLES - item["yes"]
        result.update(other_mandatory=int(not w.SEVEN & missing), all_history=int(not w.WAIT & missing),
                      actual_pattern=int(len(missing) <= 2 and not REQUIRED & missing),
                      veto_return=int(bool(missing & w.VETO)), approval=int(item["approved"]))
    return result


def independent_groups(accepted, end=B):
    # Work one pool at a time. Take the earliest possible start, then remove all overlapping starts.
    stats = {k: Counter({label: 0 for label in FIELDS}) for k in ("focus", "others")}
    by_pool = lambda q: q["pool"]
    for _, members in groupby(sorted(accepted, key=by_pool), by_pool):
        events = sorted(members, key=lambda x: (x["at"], x["cycle"]))
        candidates = [q for q in events if end - q["at"] > 1200]
        used = set()
        while candidates:
            anchor = candidates[0]
            n = next((i for i, q in enumerate(candidates) if q["at"] - anchor["at"] >= 1200), len(candidates))
            for i, q in enumerate(candidates[:n]):
                group = "others" if w.SEVEN - q["yes"] else "focus"
                if i:
                    stats[group]["overlap"] += 1
                else:
                    used.add(group)
                    stats[group]["starts"] += 1
                    stats[group].update(independent_series(anchor, events))
            candidates = candidates[n:]
        for name in used:
            stats[name]["pools"] += 1
    return {name: dict(g) for name, g in stats.items()}


def exhaustive():
    moments = [0, 1, 120, 299, 299.99, 300, 300.01, 400, 500, 599.99, 600, 600.01, 601, 700,
               900, 1000, 1150, 1199.99, 1200, 1200.01, 1201]
    anchor = review(0, 1)
    sequences = []
    for i, t in enumerate(moments):
        votes = (w.ROLES, w.SEVEN, w.ROLES - {"RUG_GUARD"}, REQUIRED | w.FLOW)[i % 4]
        sequences.append(review(t, i + 2, yes=votes, approved=i % 4 == 0))
    stats = Counter()
    for length in range(5):
        for sample in combinations(sequences, length):
            got = M.series(anchor, sample)
            want = independent_series(anchor, sample)
            assert got == want, (length, got, want)
            stats["sequences"] += 1
            stats["strict"] += want["strict_chain"]
            stats["alternate_only"] += want["any_chain"] - want["strict_chain"]
            stats["final_veto"] += want.get("veto_return", 0)
    assert stats["sequences"] == 7547
    for mask in tools["powerset"](w.ROLES):
        rows = [review(300, 2), review(600, 3, yes=mask)]
        assert M.series(anchor, rows) == independent_series(anchor, rows)
        assert M.strong(rows[-1]) == (not w.SEVEN - mask)
        stats["final_and_initial_masks"] += 1
    return dict(stats)


def randomized():
    rng = random.Random(490044)
    outcomes = Counter()
    for i in range(250):
        schedule = sorted(rng.sample(range(5400), rng.randrange(10, 130)))
        sample = []
        for cycle, t in enumerate(schedule, start=1):
            yes = rng.choice([w.SEVEN, w.ROLES, w.ROLES - {"MACRO_CHIEF"}, set(), REQUIRED | w.FLOW])
            sample.append(review(t, cycle, sample, pool=rng.randrange(6), age=rng.randrange(91), yes=yes,
                                 approved=(yes == w.ROLES and rng.random() < .3)))
        rng.shuffle(sample)
        ref = independent_groups(sample)
        got = M.summarize(sample, A, B)
        assert verify(got, R.aggregate(sample, Counter(), A, B))
        assert all(got[k] == ref[k] for k in ref)
        assert got["checked"] == len(sample) and got["unverified_or_no_time"] == 0
        assert got["extra_slots"] == 2 * ref["focus"]["starts"]
        outcomes["panels"] += 1
        outcomes["synthetic_rows"] += len(sample)
        for group in ref.values():
            outcomes["starts"] += group["starts"]
            outcomes["overlaps"] += group["overlap"]
            outcomes["strict"] += group["strict_chain"]
            outcomes["alternative_only"] += group["any_chain"] - group["strict_chain"]
    return dict(outcomes)


def specific():
    def check(sample):
        got = M.summarize(sample[::-1], A, B)
        assert verify(got, R.aggregate(sample, Counter(), A, B))
        expected = independent_groups([q for q in sample if q["market"] and A <= q["at"] < B])
        for group in expected:
            assert got[group] == expected[group]
        assert got["extra_slots"] == expected["focus"]["starts"] * 2
        return got
    assert check([])["checked"] == 0
    assert check(sequence(0, 300, 600))["focus"]["strict_chain"] == 1
    assert check(sequence(0, 600, 1200))["focus"]["strict_chain"] == 1
    assert check(sequence(0, 299, 600))["focus"]["strict_chain"] == 0
    assert check(sequence(0, 601, 1000))["focus"]["strict_chain"] == 0
    assert check(sequence(0, 50, 300, 600))["focus"]["strict_chain"] == 1
    assert check(sequence(0, (300, {"observed": 0}), 600))["focus"]["strict_chain"] == 0
    assert check(sequence(0, 600, (1201, {"observed": 1200})))["focus"]["strict_chain"] == 0
    assert check(sequence(0, (300, {"pool": 1, "asset": 0}), 600))["focus"]["strict_chain"] == 0
    assert check(sequence(0, 300, (600, {"yes": w.ROLES - {"MACRO_CHIEF"}})))["focus"]["veto_return"] == 1
    assert check(sequence(0, 300, (600, {"yes": set()}), (700, {"yes": w.ROLES, "approved": True})))["focus"]["approval"] == 0
    later = check(sequence(0, 300, 500, 1050))["focus"]
    assert (later["strict_chain"], later["any_chain"]) == (0, 1)
    cooldown = check(sequence((0, {"yes": set()}), 100, 1199.99, 1200, (1250, {"yes": set()}), 2400))
    assert (cooldown["focus"]["starts"], cooldown["focus"]["overlap"],
            cooldown["others"]["starts"], cooldown["others"]["overlap"]) == (2, 2, 1, 1)
    across = check(sequence(0, 600, 1200, 1800, 2400))
    assert (across["focus"]["starts"], across["focus"]["strict_chain"]) == (3, 2)
    edges = check(sequence(-60, 4199.99, (4200, {"pool": 1}), 4799.99, 5399.99, 5400))
    assert (edges["checked"], edges["focus"]["starts"], edges["focus"]["strict_chain"]) == (4, 1, 1)
    old = check(sequence((-60, {"market": False}), 10, 310, 610))
    assert old["checked"] == 3 and old["focus"]["strict_chain"] == 1
    duplicate = sequence(0, 300, 600)
    assert M.summarize(duplicate + [duplicate[-1]], A, B)["checked"] == 2
    duplicate_pool = duplicate + [review(610, 3, pool=1, asset=0)]
    assert M.summarize(duplicate_pool, A, B)["checked"] == 2
    damaged = sequence(0, 300, 600)
    damaged[1]["digest"] = "0" * 64
    drop = M.summarize(damaged, A, B)
    assert (drop["checked"], drop["unverified_or_no_time"], drop["focus"]["strict_chain"]) == (2, 1, 0)
    absent = M.summarize(sequence(0, (300, {"omit_time": True}), 600), A, B)
    assert absent["unverified_or_no_time"] == 1 and not absent["focus"]["strict_chain"]
    return {"shared_boundary_chains": 2, "alternate_without_strict": 1, "cooldown_across_groups": True,
            "first_70_minutes_only": True, "risk_veto_preserved": True, "duplicates_removed": 2,
            "unverified_or_missing_time_chains": 0}


def limits():
    def evidence(sample):
        q = M.summarize(sample, A, B)
        f = R.observe(sample[-1], [v["observed"] for v in sample[:-1]])
        assert q["checked"] == len(sample) and q["focus"]["strict_chain"] == 1
        assert f["history_consistent"] and not f["paired_intervals"]
        return {"strict": 1, "price_intervals_ready": 0}
    examples = {}
    examples["stale"] = evidence(sequence(*[(i, {"age": 121}) for i in (0, 300, 600)]))
    examples["future"] = evidence(sequence(*[(i, {"age": -1}) for i in (0, 300, 600)]))
    examples["conflict"] = evidence(sequence(0, 300, (310, {"observed": 300, "price": 2.}), 600))
    never_risk = sequence((0, {"yes": set()}), 300, (600, {"yes": set()}))
    assert M.summarize(never_risk, A, B)["others"]["veto_return"] == 1
    examples["persistent_veto_in_comparison_counted_as_final_veto"] = 1
    case = sequence(0, (300, {"price": 1.01}), (420, {"price": 1.03}), (750, {"price": 1.02}))
    assert M.summarize(case, A, B)["focus"]["strict_chain"] == 1
    # Latest admissible middle and start from the app's public price-window rule.
    times = [v["cur"]["observed_at"] for v in case]
    choices = [(mid, first) for first, mid in combinations(times[:-1], 2)
               if 300 <= times[-1] - mid <= 600 and 300 <= mid - first <= 600]
    middle, first = max(choices)
    assert (middle - A, first - A) == (420, 0)
    assert case[0]["cur"]["price"] < case[1]["cur"]["price"] < case[-1]["cur"]["price"]
    assert case[2]["cur"]["price"] > case[-1]["cur"]["price"]
    examples["different_middle"] = {"research_seconds": 300, "voter_seconds": 420,
                                    "research_two_rises": True, "voter_two_rises": False}
    passed = M.summarize(sequence(0, 300, (600, {"yes": REQUIRED | w.FLOW})), A, B)["focus"]
    assert (passed["actual_pattern"], passed["all_history"], passed["approval"]) == (1, 0, 0)
    examples["pattern_without_all_history_votes_or_approval"] = 1
    return examples


def bad_totals():
    sample = sequence(0, 300, (600, {"yes": w.ROLES, "approved": True}))
    normal = M.summarize(sample, A, B)
    summary = R.aggregate(sample, Counter(), A, B)
    assert verify(normal, summary)
    rejected = 0
    for key, value in [("strict_chain", 0), ("other_mandatory", 0), ("veto_return", 1),
                       ("actual_pattern", 0), ("approval", True), ("reappeared", 0),
                       ("first_available", 0), ("any_chain", 0), ("pools", 0), ("overlap", 3),
                       ("starts", 0), ("all_history", 2), ("extra_slots", 3),
                       ("checked", 1), ("unverified_or_no_time", 1)]:
        broken = deepcopy(normal)
        target = broken if key in broken else broken["focus"]
        target[key] = value
        try:
            verify(broken, summary)
        except ValueError:
            rejected += 1
        else:
            raise ValueError("undetected corruption " + key)
    return rejected


if __name__ == "__main__":
    print(json.dumps({"data": "Synthetic only", "pin": PIN, "frozen_utc": FROZEN, "prior_design": w.PIN,
                      "grid": exhaustive(), "seed_490044": randomized(), "specific": specific(),
                      "counterexamples": limits(), "invalid_totals_rejected": bad_totals()}, sort_keys=True, indent=2))
