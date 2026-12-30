"""PIP-250 local stress test. Run with Python 3.12 -B -I -S."""

import argparse
from collections import Counter
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from fixture import GOOD, T, digest, encode, fixture
from oracle import PIN, expected
from pilot import canonical, run

SOURCES = ("fixture.py", "oracle.py", "bench.py", "Plan.md", "Cases.md", "../Plan.md",
           "../first/pilot.py", "../Correction.md", "../pilot.py")
FILES = {f: digest((HERE / f).read_bytes()) for f in SOURCES}
COUNTS = dict(input=20_000, proofs=20_000, orphan_proofs=0, accepted_pools=19_200,
              representatives=18_800, ambiguous=800, missing_observations=400,
              comparable=4_000, requestable=14_800, memory_held=0, requests=6, comparisons=6)
HELD = dict(COUNTS, comparable=0, requestable=0, memory_held=18_800, requests=0, comparisons=0)
MODES = {1: "serial", 3: "parallel"}


def validate(result, ref, held=False):
    assert result["mode"] == "synthetic" and result["research_only"] is True
    assert (result["snapshot_sha256"], result["proof_sha256"]) == PIN
    assert result["decision_ms"] == T
    assert result["plan_sha256"] == FILES["../Plan.md"]
    assert result["orders"] == result["approvals"] == result["completed_sales"] == 0
    assert result["realized_net_micro"] is None
    counts, excluded = result["counts"], result["excluded"]
    assert counts == (HELD if held else COUNTS), counts
    assert excluded == {"duplicate_pool": 800, "alternate_pool": 400}
    assert counts["input"] == sum(excluded.values()) + counts["representatives"]
    assert counts["representatives"] == sum(counts[k] for k in ("comparable", "requestable", "memory_held"))
    assert result["holds"] == ({"replay": 18_800} if held else {})
    for key in ref:
        rows = result[key]
        assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
        assert [[r[k] for k in ("lane", "mint", "pool", "quote")] for r in rows] == ([] if held else ref[key])
    memory = result["memory"]["entries"]
    audit = result["audit"]
    assert len(memory) == len(audit) == len({r["mint"] for r in audit}) == 18_800
    assert {k for k, v in memory.items() if v["nominated_ms"] == T} == {x[1] for seq in ref.values() for x in seq}
    blocks = Counter()
    for row in audit:
        slot = int(row["pool"][1:]) % 50
        assert slot not in (9, 10, 11)
        assert row["mint"][1:] == row["pool"][1:]
        assert row["hold"] == ("replay" if held else None)
        assert row["blockers"] == memory[row["mint"]]["blockers"]
        assert bool(row["blockers"]) == (slot not in GOOD)
        blocks.update(row["blockers"])
        if slot in GOOD or 41 <= slot <= 44:
            margins = {6: -6_200, 42: -6_201, 43: -10_000, 44: -181_001}
            outlays = {7: 800_000, 41: 800_001, 44: 800_001}
            assert row["margin_micro"] == margins.get(slot, -2_000)
            assert row["first_outlay_micro"] == outlays.get(slot, 621_000)
        else:
            assert row["margin_micro"] is None and row["first_outlay_micro"] is None
    assert blocks == result["blockers"]


def stats(pairs):
    assert len(pairs) == 7
    for i, pair in enumerate(pairs):
        assert set(pair) == {"first", "serial", "parallel"}
        assert pair["first"] == ("serial" if i % 2 == 0 else "parallel")
        assert all(type(pair[name]) is int and pair[name] > 0 for name in MODES.values())
    medians = {name: sorted(p[name] for p in pairs)[3] for name in MODES.values()}
    maxima = {name: max(p[name] for p in pairs) for name in MODES.values()}
    wins = sum(p["parallel"] < p["serial"] for p in pairs)
    ties = sum(p["parallel"] == p["serial"] for p in pairs)
    lower = all(x["parallel"] < x["serial"] for x in (medians, maxima))
    return dict(median_ns=medians, maximum_ns=maxima, parallel_wins=wins, ties=ties,
                both_lower=lower, stress_benefit=lower and wins >= 4)


def exercise(record):
    catalog, proof = fixture()
    ref = expected(catalog, proof)
    baseline = memory = None
    samples = []
    start = datetime.now(UTC).isoformat()
    for i in range(-1, 7 if record else 0):
        sequence = (1, 3) if i == -1 or i % 2 == 0 else (3, 1)
        pair = {"first": MODES[sequence[0]]}
        for mode in sequence:
            begin = perf_counter_ns()
            result = run(catalog, proof, workers=mode)
            pair[MODES[mode]] = perf_counter_ns() - begin
            if baseline is None:
                validate(result, ref)
                baseline = canonical(result)
                assert baseline == encode(result)
                memory = canonical(result["memory"])
                metadata = {k: result[k] for k in ("counts", "excluded", "blockers")}
            else:
                assert canonical(result) == baseline, (i, mode)
            del result
        samples.append(pair)
    end = datetime.now(UTC).isoformat()
    prior = None
    for mode in MODES:
        replay = run(catalog, proof, memory, workers=mode)
        validate(replay, ref, True)
        assert replay["prior_memory_sha256"] == digest(memory)
        assert canonical(replay["memory"]) == memory
        if prior is None:
            prior = canonical(replay)
        else:
            assert canonical(replay) == prior
        del replay
    assert (digest(catalog), digest(proof)) == PIN
    assert FILES == {f: digest((HERE / f).read_bytes()) for f in SOURCES}
    evidence = dict(source_sha256=FILES, catalog_sha256=PIN[0], proof_sha256=PIN[1],
                    catalog_bytes=len(catalog), proof_bytes=len(proof), ordered=ref,
                    decision_sha256=digest(baseline), decision_bytes=len(baseline),
                    memory_sha256=digest(memory), replay_sha256=digest(prior), replay_counts=HELD,
                    complete_decisions_identical=True, **metadata)
    if not record:
        return evidence
    return dict(study="PIP-250", mode="synthetic", python=sys.version.split()[0],
                start_utc=start, end_utc=end, first_ns=samples[0], paired_ns=samples[1:],
                summary=stats(samples[1:]), evidence=evidence)


def main():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 with assertions enabled.")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("record", "check"))
    cli.add_argument("sha256", nargs="?")
    cli.add_argument("--run", type=int, choices=range(1, 10), default=1)
    args = cli.parse_args()
    path = HERE / ("Results.json" if args.run == 1 else f"Results-{args.run:02d}.json")
    if args.action == "record":
        if path.exists() or args.sha256:
            cli.error("Choose an unused run number and omit the digest.")
        receipt = exercise(True)
        raw = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
        with path.open("xb") as output:
            output.write(raw)
    else:
        raw = path.read_bytes()
        assert digest(raw) == args.sha256, "Supply the recorded SHA-256 of the timing receipt."
        receipt = json.loads(raw)
        assert receipt["mode"] == "synthetic" and receipt["study"] == "PIP-250"
        assert receipt["python"].startswith("3.12.")
        assert datetime.fromisoformat(receipt["start_utc"]) <= datetime.fromisoformat(receipt["end_utc"])
        first = receipt["first_ns"]
        assert first["first"] == "serial" and all(first[name] > 0 for name in MODES.values())
        assert receipt["summary"] == stats(receipt["paired_ns"])
        assert receipt["evidence"] == exercise(False)
    print(json.dumps({"sha256": digest(raw), "summary": receipt["summary"]}, sort_keys=True))


if __name__ == "__main__":
    main()
