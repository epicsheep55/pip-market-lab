"""PIP-234. Reconstruct recorded timing arithmetic and synthetic slot histories.

No dependencies on the screen, its benchmarks or the original verifier.
Existing receipts are only read. Repeating the check compares bytes.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
RECORDS = {
    "Bench": "BenchmarkSeal", "Reserved": "ReservedSeal",
    "Shared": "SharedSeal", "Seat": "SeatSeal",
}
ORACLE = "independent/Seat-01.json"
TIMES = 21
NAMES = ("dense", "noisy", "large")
SIZES = (1000, 5000, 20000)
SEED_SECONDS = 1_798_480_000


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(item):
    return sha((json.dumps(item, sort_keys=True, separators=(",", ":")) + "\n").encode())


def receipt(name):
    return json.loads((BASE / name).read_bytes())


def version(name):
    return sha((BASE / name).read_bytes())


def write_once(path, obj):
    raw = (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(raw)
    assert path.read_bytes() == raw, "receipt changed"
    return sha(raw)


def timings(name, ledger):
    seal = RECORDS[name] + ".json"
    assert ledger["synthetic"] is True
    assert version(seal) == ledger["shared_seal" if name == "Shared" else "seal"]
    frozen = receipt(seal)["files"]
    assert all(version(rel) == code for rel, code in frozen.items())
    rows = ledger["records"]
    assert [(r["rows"], r["case"]) for r in rows] == [(w, c) for w in SIZES for c in NAMES]
    stats = []
    for row in rows:
        cold = row["cold_ns" if name == "Bench" else "initial_ns"]
        samples = sorted(row["samples_ns"])
        assert len(samples) == TIMES == len(row["decision_sha256"])
        assert all(type(v) is int and v > 0 for v in (*samples, cold))
        assert all(len(h) == 64 and len(bytes.fromhex(h)) == 32 for h in row["decision_sha256"])
        p95 = samples[-2]
        expected = dict(median=samples[10], maximum=samples[-1], p95=p95,
                        within_second=p95 < 1_000_000_000)
        assert row["summary_ns"] == expected
        if name != "Bench":
            assert sum(row["statuses"].values()) == TIMES
        stats.append(dict(width=row["rows"], case=row["case"], initial_ns=cold, **expected))
    return stats


def positions(widths, rule, revise):
    """Direct arithmetic on eligibility positions. Only applies to these flat quotes."""
    groups = len(widths)
    slots = 12 // groups
    assert sum(widths) == 600 and slots * groups == 12
    runs, counts = [], Counter()
    recent = {}
    appearances = Counter()
    statuses = Counter()
    hashes = []
    # Group names are strings. Thus group-10 precedes group-2.
    order = sorted(range(groups), key=str)
    for t in range(60):
        visit = (order[t % groups:] + order[:t % groups]) * slots
        line = []
        for ix, group in enumerate(visit):
            eligible = [i for i in range(widths[group])
                        if rule == "lost" or recent.get((group, i), -5) <= t - 5]
            pos = eligible[ix // groups]
            if rule == "reserve" and ix == 12 - groups:
                if slots == 1 and not revise:
                    statuses["single"] += 1
                elif (group, pos) not in recent:
                    statuses["fresh"] += 1
                else:
                    opt = [j for j in eligible[slots:] if (group, j) not in recent]
                    if opt:
                        statuses["replaced"] += 1
                        pos = opt[0]
                    else:
                        statuses["unavailable"] += 1
            line.append((group, pos))
        assert len(set(line)) == 12
        assert Counter(g for g, _ in line) == dict.fromkeys(order, slots)
        recent.update(dict.fromkeys(line, t))
        appearances.update(line)
        counts.update("v" + str(g) for g, _ in line)
        hashes.append(digest([
            dict(venue=f"v{g}", pair=f"p{i}", asset=f"asset:{g}:{i}", group=f"group-{g}",
                 at=SEED_SECONDS + t * 60) for g, i in line
        ]))
        runs.append(len(recent))
    return dict(groups=groups, per_source=slots, rule=rule, unique=len(recent),
                selected=appearances.total(), peak_repeats=max(appearances.values()),
                statuses=dict(statuses), distinct_by_pass=runs, by_provider=dict(counts),
                shortlists=hashes)


def main():
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    assert sys.version_info[:2] == (3, 12)
    files = [n + ".json" for n in (*RECORDS, *RECORDS.values())]
    files += [ORACLE, "release_check/Plan.md", "release_check/check.py"]
    hashes = {n: version(n) for n in files}
    assert hashes[ORACLE] == "54b3de18053a9c86d36e9fd4abc295719b6badc8c4725e456dbf10161f128ab7"
    docs = {name: receipt(name + ".json") for name in RECORDS}
    summary = {name: timings(name, ledger) for name, ledger in docs.items()}
    misses = [dict(run=name, **r) for name, entries in summary.items() for r in entries
              if not r["within_second"]]
    reference = receipt(ORACLE)
    assert reference["mismatches"] == 0 and reference["errors"] == []
    assert len(reference["rows"]) == reference["scenarios"] == 717
    assert sum(len(r["actual"]) for r in reference["rows"]) == reference["calls"] == 1386
    for r in reference["rows"]:
        assert r["actual"] == [r["reference"]] * (1 if r["status"] == "ValueError" else 2)
    assert docs["Reserved"]["seal"] == docs["Shared"]["seal"]
    for first, again in zip(docs["Reserved"]["records"], docs["Shared"]["records"], strict=True):
        assert all(first[k] == again[k] for k in ("decision_sha256", "statuses", "prior_names"))
    comparison = {}
    for name in ("Reserved", "Shared", "Seat"):
        rebuilt = [positions([600 // groups] * groups, rule, name == "Seat")
                   for groups in (6, 12) for rule in ("lost", "standard", "reserve")]
        assert rebuilt == docs[name]["coverage"], name
        comparison[name] = [{k: r[k] for k in ("groups", "rule", "unique", "selected", "statuses")}
                            for r in rebuilt]
    uneven = positions([10] + [118] * 5, "reserve", True)
    assert uneven["statuses"] == dict(fresh=5, replaced=46, unavailable=9) and uneven["unique"] == 106
    for key, built in zip(("six", "twelve", "uneven"), (rebuilt[2], rebuilt[5], uneven), strict=True):
        assert reference["coverage"][key] == built["distinct_by_pass"]
        assert reference["dispositions"][key] == built["statuses"]
        assert built["distinct_by_pass"][:5] == [12, 24, 36, 48, 60]
    assert hashes == {n: version(n) for n in files}
    info = dict(sources=hashes, synthetic=True, measured_sample_count=36 * TIMES,
                shared_ranking_digest_comparisons=9 * TIMES, balanced_shortlists_compared=3 * 6 * 60,
                independent_cases=717, independent_calls=1386, coverage=comparison,
                uneven=dict(unique=uneven["unique"], selected=uneven["selected"],
                            statuses=uneven["statuses"]), timing_ns=summary, missed_p95=misses)
    print(write_once(HERE / "Check.json", info))
    print("Retained p95 misses", [(r["run"], r["width"], r["case"]) for r in misses])
    print("Final timing p95 ns", [r["p95"] for r in summary["Seat"]])
    print("Final coverage", [r["unique"] for r in rebuilt], uneven["unique"])


if __name__ == "__main__":
    main()
