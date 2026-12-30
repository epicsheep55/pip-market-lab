"""No raw source reader. Only generated inputs and a fixed subset of published research functions."""
import ast
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from runpy import run_path
import sys
from types import SimpleNamespace as NS

assert sys.version_info[:2] == (3, 12) and __debug__
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
A = NS(**run_path(str(HERE / "arithmetic.py")))
PINS = {
    "visits/Design.json": "44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d",
    "visits/review.py": "537036f5ae567d443d16b5be98d037c5eeacdf67d9f7cfe86ab04aa96de4557d",
    "teams/gate_causes/Frozen.json": "088d2799e3ac075ccaf1d4465e7e7daa80a309c9ac282b01bcd7c2b71bd6c785",
    "teams/gate_causes/classifier.py": "873b3dc391c6475bc34d3284b84644561d76b827486a7630d5423d6b70d659c1",
}


def pinned(name):
    path = LAB / name
    assert path == path.resolve() and not path.is_symlink()
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == PINS[name]
    return raw


def isolate(name, fields, functions, environment):
    source = ast.parse(pinned(name))
    selected = []
    for x in source.body:
        if isinstance(x, ast.FunctionDef) and x.name in functions:
            selected.append(x)
        if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name) and x.targets[0].id in fields:
            selected.append(x)
    assert len(selected) == len(fields) + len(functions)
    exec(compile(ast.Module(selected, []), name, "exec"), environment)
    return NS(**environment)


def lock():
    prior = json.loads(pinned("visits/Design.json"))
    assert prior["plan"]["intervals"] == [list(z) for z in A.WINDOWS[:5]]
    assert prior["plan"]["sources"]["review.py"] == PINS["visits/review.py"]
    gate = json.loads(pinned("teams/gate_causes/Frozen.json"))
    assert gate["design"]["base"] == PINS["visits/Design.json"]
    for k in ("teams/gate_causes/classifier.py", "visits/review.py"):
        assert gate["design"]["sources"]["work/pip-lab-v1/" + k] == PINS[k]
    v = isolate("visits/review.py", set("VERSION NAMES VETOES MINIMUM WAIT".split()),
                set("strict num enc sha unique_pairs decode fresh marks observe roll aggregate".split()),
                dict(collections=NS(Counter=Counter, defaultdict=defaultdict), hashlib=NS(sha256=sha256),
                     json=json, math=math, INTERVALS=A.WINDOWS))
    f = isolate("teams/gate_causes/classifier.py", set(("BASE_PIN GATE REQUIRED ROUTE PRIMARY LEG_MESSAGES "
                "CAUSES DEFER FEES").split()), set("check summarize group select verify_subset prior report".split()),
                dict(Counter=Counter, sha256=sha256))
    assert set(v.NAMES) == A.W.ROLES and set(f.FEES) == A.FEES and f.CAUSES == A.CAUSES
    assert f.REQUIRED == A.NO_FIELDS and f.GATE == A.GATE and f.BASE_PIN == PINS["visits/Design.json"]
    return v, f


V, F = lock()
ROLES = set(V.NAMES)
MASKS = [
    ROLES - {A.GATE, "WHALE_TRACKER"}, ROLES, ROLES, ROLES - F.ROUTE - {A.GATE},
    ROLES - {A.GATE}, set(), ROLES - {A.GATE, "RUG_GUARD"}, set(V.MINIMUM),
]


def event(stamp, cycle, mask, pool=1, *, approved=False, reason="unknown", same=0, market=True,
          quote="verified_full", fee="before_network", match=True):
    key = (str(pool), "pool", "quote", "venue", "program")
    p = dict(pool=key, at=stamp, cycle=cycle, observed_at=stamp, audit_at=stamp, price=1., depth=5000.,
             top=10., largest=1., mint_disabled=True, freeze_disabled=True, safe=True)
    label = "positive" if A.GATE in mask else reason
    assert same <= len(F.ROUTE - mask)
    assert not approved or (V.MINIMUM <= mask and len(mask) >= 10)
    return dict(pool=key, cycle=cycle, at=stamp, cur=p, observed=p, yes=set(mask), approved=approved, market=market,
                waiting=set(), flagged=False, match=match, cause=label, quote_state=quote,
                fee_check=fee if label == "immediate_loss" else None, same_route=same)


def prepare(raw):
    # Make a synthetic digest without importing or calling the app or reading any scanner file.
    records = deepcopy(raw)
    used = Counter((r["pool"][0], r["cycle"]) for r in records)
    by_pool = defaultdict(list)
    for r in sorted(records, key=lambda item: (item["at"], item["cycle"])):
        prev = [x for x in by_pool[r["pool"]] if 0 <= r["at"] - x["at"] <= 3600]
        h = dict(current=r["cur"], previous=prev, flagged=False, verified=True)
        r["digest"] = V.sha(V.enc(dict(version=V.VERSION, history=h))) if r["match"] else "0" * 64
        if used[(r["pool"][0], r["cycle"])] == 1:
            by_pool[r["pool"]].append(r["observed"])
    return records


def release(index, raw, errors=None):
    a, b = A.WINDOWS[index]
    rows = prepare(raw)
    issues = Counter(errors or {})
    counts = V.aggregate(rows, issues.copy(), a, b)
    body = V.enc(dict(pin=F.BASE_PIN, summary=counts)) + b"\n"
    classified = F.report(V, rows, issues, a, b, body, V.sha(body))
    return counts, classified


def ordinary(index, *, bad_history=False, issue=None, alternative=False):
    a, b = A.WINDOWS[index]
    rows = []
    for i, stamp in enumerate(range(a, b, 180)):
        j = i % len(MASKS)
        label = "immediate_loss" if j == 4 else ("impact" if alternative else "unsupported_route")
        rows.append(event(stamp, 100 * index + i + 1, MASKS[j], approved=j == 2, reason=label,
                          same=3 if j == 3 else int(j == 5), quote="unknown" if j == 5 else "verified_full",
                          fee=sorted(A.FEES)[i // 8 % 4], match=not bad_history or i != 3))
    return release(index, rows[::-1], issue)


def checks_calendar():
    assert len(A.WINDOWS) == 14 and A.EDGES[-1] - A.EDGES[0] == 85800
    assert [b - a for a, b in A.WINDOWS] == [1200] + [5400] * 4 + [7200] * 8 + [5400]
    releases = [ordinary(i) for i in range(14)]
    result = A.day(releases)
    allc = result["available_only"]
    assert (allc["regular"], allc["available"], allc["seconds_available"]) == (14, 14, 85800)
    assert allc["totals"]["rows"] == 7 + 30 * 5 + 40 * 8
    assert all("pools" not in k and "gap" not in k for k in allc["totals"])
    assert all(p["first_pool"] == 1 for p in result["periods"])
    assert sum(p["first_pool"] for p in result["periods"]) == 14
    assert result["periods"][0]["gate_only_ten"] == 2
    assert (result["periods"][0]["actual"], result["periods"][0]["approved"]) == (2, 1)
    assert (result["periods"][0]["three_route_no"], result["periods"][0]["shared_gate_and_three"]) == (2, 1)
    # First at 1199.99 is not another independent opportunity. Exactly 1200 resets the count.
    a, b = A.WINDOWS[5]
    sequence = [event(a + delay, i + 1, set(), reason=("impact" if i % 2 else "unknown"))
                for i, delay in enumerate((-1, 0, 1199.99, 1200, 2399.99, 2400, 7199, 7200))]
    v, f = release(5, sequence)
    q = A.verify(5, v, f)
    assert (q["rows"], q["first_20m"], q["first_pool"], q["repeat_reviews"]) == (6, 4, 1, 5)
    first_next = A.verify(6, *release(6, sequence))
    assert first_next["first_pool"] == first_next["first_20m"] == first_next["rows"] == 1
    # Both periods pass despite a 340-second gap across their shared boundary.
    left = [event(t, i + 1, ROLES) for i, t in enumerate(range(a, b - 170, 180))]
    left.append(event(b - 170, 1000, ROLES))
    right = [event(t, i + 1001, ROLES) for i, t in enumerate(range(b + 170, b + 7200, 180))]
    assert A.verify(5, *release(5, left))["regular"] and A.verify(6, *release(6, right))["regular"]
    assert right[0]["at"] - left[-1]["at"] == 340
    late = [event(t + (0.01 if i == 1 else 0), i + 1, ROLES) for i, t in enumerate(range(a, b, 180))]
    test = A.verify(5, *release(5, late))
    assert test["gap"] == 181 and not test["regular"]
    return dict(periods=14, seconds=85800, reviews=allc["totals"]["rows"], interval_firsts_for_one_pool=14,
                cross_boundary_gap_seconds=340, both_neighbors_regular=True, spacing_marks_in_six_reviews=4,
                over_180_seconds_rounded=181, eligible_patterns_first_block=2, approvals_first_block=1)


def checks_missing():
    sample = [ordinary(i) for i in range(14)]
    sample[2] = None
    sample[3] = release(3, [])
    sample[4] = ordinary(4, bad_history=True)
    sample[5] = ordinary(5, issue={"reference_or_other": 4, "other_roster": 1})
    sample[6] = ordinary(6, issue={"invalid_evidence": 1})
    a, b = A.WINDOWS[7]
    stream = [event(t, i + 1, set()) for i, t in enumerate(range(a, b, 180))]
    dup = [event(a - 1, 5000, set(), pool=2), event(a, 5000, set(), pool=2)]
    sample[7] = release(7, stream + dup)
    outcome = A.day(sample)
    rows = outcome["periods"]
    assert rows[2] is None and rows[3]["empty"] and not rows[3]["regular"]
    assert not rows[4]["regular"] and rows[5]["regular"] and not rows[6]["regular"]
    assert sample[7][0]["excluded"] == {"duplicate": 2} and rows[7]["rows"] == 40 and not rows[7]["regular"]
    total = outcome["available_only"]
    assert (total["regular"], total["available"], total["seconds_available"], total["empty"]) == (9, 13, 80400, 1)
    assert A.day([None] * 14)["available_only"]["totals"] is None
    assert A.day([release(i, []) for i in range(14)])["available_only"]["totals"]["rows"] == 0
    return dict(available=13, regular=9, empty=1, seconds_available=80400, excluded_duplicate_copies=2,
                passive_only_exclusions_clean=True, unmeasured_totals=None, measured_empty_count=0)


def refuses(call):
    try:
        call()
    except (TypeError, KeyError, ValueError, IndexError):
        return True
    return False


def checks_damage():
    samples = [ordinary(i) for i in range(14)]
    bad = [(0, "start", A.EDGES[2]), (0, "end", A.EDGES[3]), (0, "all.rows", False),
           (0, "all.actual_pattern", 0), (0, "all.stored_approvals", 0), (0, "largest_absence_seconds", 0),
           (0, "all.best", 10), (0, "all.negative.MACRO_CHIEF", 0), (1, "all.totals.gate_yes", 1),
           (1, "all.totals.route_no_3", 0), (1, "all.totals.route_same_all_three", 99),
           (1, "all.quote_state.verified_full", 0), (1, "all.by_cause.positive.rows", 0),
           (1, "all.gate_no.ten_plus", 0), (1, "mandatory_except_gate.totals.ten_plus", 0),
           (1, "all.totals.first_20m", 30), (1, "all.totals.first_pool", 0),
           (1, "all.by_cause.immediate_loss.before_network", 99), (1, "rug_yes.totals.rug_no", 2),
           (1, "all.totals.extra", 0), (1, "all.by_cause.extra", {})]
    for side, path, value in bad:
        trial = deepcopy(samples[1])
        dest = trial[side]
        names = path.split(".")
        for name in names[:-1]:
            dest = dest[name]
        dest[names[-1]] = value
        assert refuses(lambda: A.verify(1, *trial)), path
    failures = [samples[:-1], samples + [None], list(reversed(samples)), [samples[1], *samples[1:]],
                [(samples[0][0], {"verification_failed": 1}), *samples[1:]], [(None, samples[0][1]), *samples[1:]]]
    assert all(refuses(lambda q=x: A.day(q)) for x in failures)
    # Identical vote summaries do not bind the refusal wording. This is an important limit.
    left, first = ordinary(1)
    right, second = ordinary(1, alternative=True)
    assert left == right and first != second
    assert A.verify(1, left, first)["causes"] != A.verify(1, left, second)["causes"]
    assert V.sha(V.enc(first)) != V.sha(V.enc(second))
    return dict(changed_fields_rejected=len(bad), bad_or_incomplete_inputs_rejected=len(failures),
                same_votes_different_categories=True, need_external_release_binding=True)


if __name__ == "__main__":
    print(json.dumps(dict(scope="Synthetic review summaries only", prior_research=PINS,
                          calendar=checks_calendar(), availability=checks_missing(), damage=checks_damage()),
                     indent=2, sort_keys=True))
