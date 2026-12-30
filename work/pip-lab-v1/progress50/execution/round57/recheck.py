"""Read-only PIP-415 verification. Python 3.12 -B -I -S, no other inputs."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
API = runpy.run_path(str(HERE / "adapter.py"))
ARCHIVE = API["ARCHIVE"]
adapt = API["adapt"]
seal = API["OLD"]["seal"]


def prior(name):
    return API["checked"]("round49", name, ARCHIVE["pins_sha256"][name])


prior("fixtures.py")
FACTORY = runpy.run_path(str(HERE.parent / "round49/fixtures.py"))


def isolated(trace, pin):
    """Check application call paths during translation only, after all static loads."""
    calls = set()
    forbidden = {"open", "write", "sleep", "socket", "connect", "send", "recv", "urlopen",
                 "stream", "_request", "enrich_quotes", "_leg", "create_task", "run_until_complete",
                 "monotonic", "time", "system", "Popen"}
    def note(frame, event, arg):
        if event == "call":
            calls.add(frame.f_code.co_name)
        elif event == "c_call":
            calls.add(arg.__name__)
    before = deepcopy(trace)
    old = sys.getprofile()
    sys.setprofile(note)
    try:
        out = adapt(trace, pin)
    finally:
        sys.setprofile(old)
    assert trace == before and seal(trace) == pin
    assert not (calls & forbidden)
    assert out["calls"] == out["delay_ms"] == out["verified_trades"] == out["official_credit"] == 0
    assert out["trusted"] is out["admissible"] is out["live_authority"] is False
    return out["rows"]


def batches(independent):
    pins = json.loads(prior("Pins.json"))
    totals = Counter()
    returns, durations, gaps = Counter(), [], Counter()
    for name, trace, _ in FACTORY["examples"]():
        original = ARCHIVE["examples"][name]
        pin = pins[name]
        assert seal(trace) == pin
        result = isolated(trace, pin)
        totals.update(batches=1, starts=len(trace["events"]), slots=len(result))
        assert len(trace["events"]) == original["starts"]
        for c, row in zip(trace["candidates"], result, strict=True):
            assert c["complete"] is (c["id"] in original["original"])
            assert row["kept"] is (c["id"] in original["retained"])
            assert row["body_ok"] is row["kept"]
            assert row["admissible"] is False
            if c["complete"]:
                totals["completed_pairs"] += 1
            if not row["kept"]:
                assert "amounts" not in row and "facts" not in row
                totals["withheld_pairs" if c["complete"] else "unbound_slots"] += 1
                continue
            totals["retained_pairs"] += 1
            assert row["state"] == "provisional" and row["checker_state"] == "unavailable"
            gaps.update(row["reasons"])
            old = original["minima"][c["id"]]
            amounts, facts = row["amounts"], row["facts"]
            assert amounts == dict(principal="500000", units=old["token_units"], back=old["micro_usdc"])
            assert amounts["units"] == "992600"
            returns[amounts["back"]] += 1
            assert facts["http_codes"] == [200, 200] and facts["impact_pp"] == ["0.25", "0.25"]
            assert facts["requested_bps"] == facts["reported_bps"] == [74, 74]
            assert facts["output_raw"] == ["1000000", "490000" if amounts["back"] == "486374" else "520000"]
            durations.append(facts["elapsed_ms"])
            assert 0 <= durations[-1] <= 12000
            for side in ("buy", "sale"):
                e = trace["events"][c[side]]
                totals["selected_" + side + "_retry"] += int(e["phase"].endswith("_retry"))
    assert all(independent[k] == v for k, v in totals.items())
    assert totals["retained_pairs"] == ARCHIVE["retained"] == 13
    assert returns == independent["minimum_counts"] and set(gaps.values()) == {13}
    assert ARCHIVE["completed_original_pairs"] == totals["completed_pairs"] == 15
    return dict(**totals, compatible_bodies=totals["retained_pairs"], principal_micro_usdc=500000,
                minimum_units="992600", minimum_back_micro_usdc=dict(returns),
                elapsed_range_ms=[min(durations), max(durations)], signed_pp=["0.25", "0.25"],
                requested_bps=74, reported_bps=74, same_gaps_per_pair=dict(gaps),
                provisional=13, checker_unavailable=13, admissible=0)


def worker(name, file="audit.py"):
    return runpy.run_path(str(HERE / name / file))["check"]


def synthetic():
    # The first status oracle treated legacy-only impact as direct V2 evidence.
    # Check the original still fails on precisely that expectation.
    args = FACTORY["fixture"], seal, adapt
    try:
        worker("setup_cost")(*args)
    except AssertionError as err:
        assert str(err) == "legacy"
    else:
        raise AssertionError("lost initial counterexample")
    probes = {}
    for name in ("exact_units", "fee_room", "lot_floor", "repeat_asset", "stop_gap", "setup_cost", "critic"):
        run = worker(name, "revised.py" if name == "setup_cost" else "audit.py")
        probes[name] = run(*args)
    assert probes["setup_cost"]["strict_survivors_held"] == 66
    assert probes["exact_units"]["stricter_holds"] == 4
    counts = {name: next(q[k] for k in ("checks", "cases", "total", "tested") if k in q)
              for name, q in probes.items()}
    assert sum(counts.values()) == 628
    return dict(cases=counts, total=sum(counts.values()), initial_status_oracle="legacy_only_mismatch_preserved",
                body_constraints_at_issue={"ambiguous_metadata_or_legacy_only":66, "quantity_floor_or_profile":4},
                timing_controls=probes["stop_gap"]["groups"], direct_impact=probes["fee_room"]["outcomes"])


def verify():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    assert sha256((HERE/"Contract.md").read_bytes()).hexdigest() == (
        "74d66ae0e119a4741e7496106c5fc4dc77cdcf0ca81301b8be5d09af8b2f5292")
    census, mapping = worker("cash_cap")(), worker("quote_guard")()
    summary = batches(census)
    attacks = synthetic()
    owners = json.loads((HERE/"Contributions.json").read_bytes())
    assert set(owners) == {"execution", "cash_cap", "quote_guard", *attacks["cases"]}
    digest = sha256()
    for path in sorted([HERE/"adapter.py", HERE/"recheck.py", HERE/"Contract.md", HERE/"Contributions.json",
                        *HERE.glob("*/audit.py"), HERE/"setup_cost/revised.py"]):
        digest.update(path.relative_to(HERE).as_posix().encode() + b"\0" + sha256(path.read_bytes()).digest())
    return dict(task="PIP-415", code_and_owners_sha256=digest.hexdigest(), owners=len(owners),
                closed_synthetic_batches=summary, original_summary_fields=mapping["direct_minimum_fields"],
                required_confirmation_fields=mapping["receipt_fields"],
                relative_zero_retained_buys=census["relative_zero_retained_buys"], probes=attacks,
                trusted=False, live_authority=False, verified_trades=0, official_credit=0, calls_added=0,
                delays_added_ms=0, second_receipts_issued=0, new_price_observations=0)


def render():
    return (json.dumps(verify(), sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


if __name__ == "__main__":
    if render() != (HERE / "Results.json").read_bytes():
        raise SystemExit("Report mismatch")
    print("PIP-415 verified. 13 compatible synthetic pairs, 0 admissible observations, 0 added calls.")
