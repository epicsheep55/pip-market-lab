"""PIP-389. Reproduce the frozen before/strict tests and both rejected scheduling ideas."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
SCREEN = HERE.parents[1] / "steps/screen"
OWNERS = ("cash_cap", "critic", "exact_units", "fee_room", "lot_floor",
          "quote_guard", "repeat_asset", "setup_cost", "stop_gap")


def get(path):
    p = HERE / path
    assert p.resolve() == p
    return runpy.run_path(str(p))


def startup():
    for stage in ("before", "strict"):
        for file, pin, match in (
            ("main.py", "844fcba2ecc344a1270e9160d80838f66257bc143cc15e937452853ee7ebfb0e",
             'ap.add_argument("--interval", default=30'),
            ("core/opportunities.py", "329f5691d1b8a37df569159b10a942caca8b9a36b1f7e029254c50f86dbbc622",
             'return max(5., interval - elapsed)')):
            raw = (SCREEN / stage / file).read_bytes()
            assert sha256(raw).hexdigest() == pin and match.encode() in raw


def compare(replay, independent):
    groups = Counter()
    agreement = 0
    for g in independent["groups"]:
        for order, old, new in zip(independent["orders"], g["before"], g["strict"], strict=True):
            spec = dict(modes=dict(A="conflict", B="retry", C="retry"), order=order,
                        delays={"*":g["latency_seconds"]}, alternate=g["retry_cooldown_remaining_seconds"])
            for variant, expect in (("before", old), ("strict", new)):
                data = replay(variant, **spec)
                assert data["complete"] == ([] if expect == "-" else [expect])
                agreement += 1
            groups["same" if old == new else "loss" if new == "-" else "gain" if old == "-" else "switch"] += 1
    assert groups == {"same":22, "loss":4, "gain":2, "switch":2}
    return dict(outcomes=dict(groups), paired_cases=groups.total(), independent_winners_matched=agreement)


def cases(replay, independent):
    def both(**kw):
        return {k:replay(k, **kw) for k in ("before", "strict")}

    tests = {}
    warmup = both(modes=dict(A="clean", B="clean", C="sale_retry"), delays={"*":2.5})
    assert warmup["before"] == warmup["strict"]
    prior = warmup["strict"]
    assert prior["next_alternate"] == 35 and prior["end"] == 17.5
    assert prior["complete"] == list("ABC") and prior["calls"][-1][1:3] == ["sale_retry",15.0]
    tests["prior_pair_queue"] = prior
    # Equal offsets from the two scan starts to the two queue starts.
    # No outage or approval. A 30s cadence can leave an active 5s rolling limit.
    prior_left = prior["next_alternate"] - 30
    for kind in ("conflict", "nonfinite"):
        warm = both(modes=dict(A=kind, B="retry", C="retry"), alternate=prior_left)
        assert warm["before"]["complete"][-1] == "C" and warm["before"]["end"] == 10.6
        assert warm["strict"]["complete"] == [] and warm["strict"]["end"] == 4.3
        assert warm["before"]["calls"][-3][2:] == [6.3, 6.4]
        assert warm["strict"]["calls"][-1][2:] == [4.2, 4.3]
        tests["warm_"+kind] = warm
    slow = {"*":3.8, ("A","buy"):3., ("A","buy_retry"):.1, ("B","buy"):.1}
    for middle in ("retry", "bad_sale"):
        runs = both(modes=dict(A="detour_conflict", B=middle, C="clean"), delays=slow)
        for k, run in runs.items():
            assert [round(t[2]*10) for t in run["calls"]] == independent[k]["starts"]
        assert runs["before"]["complete"] == ["C"] and runs["before"]["end"] == 14.8
        assert runs["strict"]["complete"] == (["B"] if middle == "retry" else [])
        assert runs["strict"]["end"] == 20 and runs["strict"]["status"]["C"] == "exit quote timed out"
        assert runs["strict"]["calls"][-1] == ["C","sale",16.5]
        assert runs["strict"]["status"]["A"] == "entry conflicting route percentage"
        if middle == "bad_sale":
            assert runs["strict"]["status"]["B"] == "exit invalid slippage threshold"
        tests["cold_"+middle] = runs
    # A direct route that also meets the illustrative reference cost floor.
    # Reordering is a control only. Do not count it as an observed outcome.
    floor = dict(A="detour_conflict", B="bad_sale", C="clean_floor")
    proof = both(modes=floor, delays=slow)
    proof["strict_C_first"] = replay("strict", order="CAB", modes=floor, delays=slow)
    assert proof["before"]["minima"]["C"] == proof["strict_C_first"]["minima"]["C"] == 516152
    assert 516152 >= (19 * 500000 + 19)//20 + 2*20000
    assert proof["strict"]["minima"] == {} and proof["strict"]["status"]["C"] == "exit quote timed out"
    tests["direct_floor_control"] = proof
    # A valid return retry can also move a previously successful C past its deadline.
    timings = {("A","buy"):4.4, ("A","sale"):3.9, ("B","buy"):4.3, ("B","sale"):3.1,
               ("B","sale_retry"):4.4, ("C","buy"):2.4, ("C","sale"):1.6}
    ask = both(modes=dict(A="conflict", B="sale_retry", C="clean"), delays=timings)
    assert ask["before"]["complete"] == ["C"] and ask["before"]["end"] == 19.7
    assert ask["strict"]["complete"] == ["B"] and ask["strict"]["status"]["C"] == "exit quote timed out"
    tests["sale_gate"] = ask
    return tests, slow


def controls(replay):
    identical = {}
    for name, modes, extra, count in (
        ("clean", ("clean",)*3, {}, 6),
        ("one_shared_retry", ("retry","clean","clean"), {}, 7),
        ("warm_due", ("clean",)*3, {"due":2.1}, 6),
        ("duplicate", ("duplicate","clean","clean"), {}, 5),
        ("rate_limit", ("429","clean","clean"), {}, 1),
        ("hard_leg_limit", ("clean",)*3, {"delays":{"A":4.6}}, 5),
        ("no_reset", ("clean",)*3, {"delays":{"*":3.5}}, 6)):
        pair = [replay(stage, modes=dict(zip("ABC", modes)), **extra) for stage in ("before","strict")]
        run = pair[0]
        assert run == pair[1] and run["n"] == count
        identical[name] = dict(n=count, end=run["end"], complete=run["complete"], status=run["status"])
    assert identical["one_shared_retry"]["end"] == 12.7
    assert identical["rate_limit"]["status"]["C"] == "entry on cooldown"
    assert identical["duplicate"]["status"]["A"] == identical["hard_leg_limit"]["status"]["A"] == "entry unavailable"
    assert identical["no_reset"]["end"] == 20 and identical["no_reset"]["complete"] == ["A","B"]
    return identical


def disprove(replay, slow):
    first = HERE / "Initial.py"
    assert sha256(first.read_bytes()).hexdigest() == "8ae7148259ce14532ceb9101b7508a6539fc3e60371ff9766aad7872335ff550"
    initial = get("Initial.py")["replay"]
    reports = {}
    for name, fn, b, c, delays in (
        ("first_extra_call", initial, "bad_retry", "retry", {}),
        ("forfeit_prevents_second_retry", replay, "bad_retry", "retry", {}),
        ("malformed_recovery", replay, "bad_sale", "clean", slow),
        ("fast_lost_B", replay, "retry", "clean", {}),
        ("missed_rate_limit", replay, "retry_429", "clean", {})):
        pairs = {tag:fn(tag, modes=dict(A="detour_conflict", B=b, C=c), delays=delays)
                 for tag in ("strict", "reserve")}
        assert pairs["reserve"]["held"] == ["B"]
        assert all(r["status"]["A"] == "entry conflicting route percentage" for r in pairs.values())
        reports[name] = pairs
    assert [x["n"] for x in reports["first_extra_call"].values()] == [4,5]
    assert [x["n"] for x in reports["forfeit_prevents_second_retry"].values()] == [4,3]
    assert [x["complete"] for x in reports["malformed_recovery"].values()] == [[],["C"]]
    assert [x["complete"] for x in reports["fast_lost_B"].values()] == [["B","C"],["C"]]
    assert [x["n"] for x in reports["missed_rate_limit"].values()] == [3,4]
    assert reports["missed_rate_limit"]["strict"]["status"]["C"] == "entry on cooldown"
    return reports


def check():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    startup()
    replay = get("replay.py")["replay"]
    workers = {name:get(name+"/audit.py")["check"]() for name in OWNERS}
    tests, slow = cases(replay, workers["critic"])
    counts = compare(replay, workers["repeat_asset"])
    unchanged = controls(replay)
    failed = disprove(replay, slow)
    conclusion = dict(issue="PIP-389", contributors=1+len(workers), synthetic_only=True,
        scored_positions=0, actual_calls=0, live_authority=False, before_vs_strict=counts,
        deadline_seconds=20, simultaneous_start_bound=7, complete_pair_bound=3, alternate_bound=1,
        counterexample="The previously completed C pair timed out under strict after B took the shared alternate.",
        malformed_replacement_counts=[1,0], warm_retry_counts=[1,0],
        direct_control_micro_usdc=dict(reference_requirement=515000, before_minimum=516152,
                                      strict_behind_detour=None, strict_first=516152),
        reservation_experiments="Both rejected. A valid pair can be lost or one extra request started.",
        decision="Keep strict holds. Do not change scheduling or count a missing price as a reviewed rejection.",
        assumption="Three simultaneous eligible tasks on one client with fixture-defined latencies and replies.")
    paths = ["Initial.py","replay.py","recheck.py","Plan.md"] + [k+"/audit.py" for k in OWNERS]
    details = dict(cases=tests, controls=unchanged, failed_experiments=failed,
                   source_checks=workers, code_sha256={k:sha256((HERE/k).read_bytes()).hexdigest() for k in paths})
    return {"Conclusion.json":conclusion, "Traces.json":details}


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False)+"\n").encode("ascii")


if __name__ == "__main__":
    files = check()
    for name, contents in files.items():
        assert (HERE/name).read_bytes() == encode(contents)
    print("PIP-389. Reproduced 30 paired cases, 60 independent outcomes, 7 controls and both failed mitigations.")
    print(json.dumps(files["Conclusion.json"], sort_keys=True))
