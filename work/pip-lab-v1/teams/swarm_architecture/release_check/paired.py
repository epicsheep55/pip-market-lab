"""Independent saved timing arithmetic and reconstructed decisions for paired decoding."""
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME))
from check import BASE, digest, receipt, version, write_once
sys.path.insert(0, str(BASE / "independent"))
from seat_ref import decode, choose
from invented import snapshot


def full_queues(c):
    # Enumerate the complete waiting list once with independently implemented
    # quote checks. Preserve paused and denied providers even in the rank view.
    providers = {k: (100000 if slots else 0, pause, deny)
                 for k, (slots, pause, deny) in c.providers.items()}
    result = choose(replace(c, providers=providers, capacity=100000))
    assert result["counts"]["waiting"] == len(result["shortlist"])
    assert not {"budget", "capacity"} & set(result["rejects"])
    queues = defaultdict(list)
    for p in result["shortlist"]:
        queues[p["group"]].append(p)
    return queues, result


def ranked(c, turn, queues, view):
    used = dict.fromkeys(c.providers, 0)
    rank = sorted(queues)
    cursor = dict.fromkeys(rank, 0)
    rejected = Counter(view["rejects"])
    output = []
    while len(output) < 12:
        group = rank[turn % len(rank)]
        turn += 1
        while cursor[group] < len(queues[group]):
            item = queues[group][cursor[group]]
            cursor[group] += 1
            place = item["venue"]
            if used[place] == c.providers[place][0]:
                rejected["budget"] += 1
            else:
                used[place] += 1
                output.append(item)
                break
        assert sum(cursor.values()) < view["counts"]["waiting"]
    rejected["capacity"] = view["counts"]["waiting"] - sum(cursor.values())
    counts = dict(view["counts"], selected=len(output))
    return dict(counts=counts, shortlist=output, rejects=dict(+rejected),
                used=used, research_only=True)


def rebuilt(size, case, original, final):
    sample = decode(snapshot(size, case), "fixed history", 0)
    queues, view = full_queues(sample)
    initial = [ranked(sample, turn, queues, view) for turn in range(21)]
    assert [digest(result) for result in initial] == original["decision_sha256"]
    names = {p["asset"] for result in initial for p in result["shortlist"]}
    assert len(names) == final["prior_names"]
    assert all(name not in sample.last or sample.last[name] <= sample.now - 300 for name in names)
    previous = set(sample.last) | names
    for result, expected in zip(initial, final["decision_sha256"], strict=True):
        line = result["shortlist"]
        first = line[0]
        indices = [i for i, row in enumerate(line) if row["group"] == first["group"]]
        pos = indices[1] if len(indices) > 1 else 0
        source = line[pos]["venue"]
        line[pos] = next(p for p in queues[first["group"]]
                         if p["venue"] == source and p["asset"] not in previous)
        assert sum(p["asset"] not in previous for p in line) == 1
        assert digest(result) == expected
    assert final["statuses"] == {"replaced": 21}


def main():
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    assert sys.version_info[:2] == (3, 12)
    files = ["release_check/paired.py", "release_check/check.py", "release_check/Demo.json",
             "DemoBench.json", "DemoSeal.json", "Seat.json", "Bench.json",
             "independent/seat_ref.py", "independent/benchmark.py", "independent/oracle.py"]
    hashes = {name: version(name) for name in files}
    seal = receipt("DemoSeal.json")
    assert all(version(k) == v for k, v in seal["files"].items())
    assert all(version(k) == v for k, v in receipt("release_check/Demo.json")["sources"].items())
    archive = receipt("DemoBench.json")
    assert archive["seal"] == hashes["DemoSeal.json"]
    assert archive["research_only"] is archive["synthetic"] is True
    assert archive["samples_per_mode"] == 21 and archive["thread_limit"] == 4
    assert archive["python"][:2] == [3, 12] and archive["clock"] == "perf_counter_ns"
    start, end = map(datetime.fromisoformat, (archive["began_utc"], archive["ended_utc"]))
    assert datetime.fromisoformat(seal["utc"]) <= start < end
    controls = receipt("Bench.json")["records"]
    seats = receipt("Seat.json")["records"]
    for raw, final in zip(controls, seats, strict=True):
        assert (raw["rows"], raw["case"]) == (final["rows"], final["case"])
        rebuilt(raw["rows"], raw["case"], raw, final)
    records = archive["records"]
    assert [r["case"] for r in records] == ["dense", "noisy", "large"]
    total = 0
    outcomes = []
    for r, final in zip(records, seats[-3:], strict=True):
        assert r["rows"] == 20000 and r["case"] == final["case"]
        assert r["batches"] == (6 if r["case"] == "dense" else 7)
        assert r["decision_sha256"] == final["decision_sha256"]
        values = r["samples_ns"]
        stats = {}
        for key in ("direct", "threads"):
            samples = sorted(values[key])
            first = r["initial_ns"][key]
            assert len(samples) == 21 and all(type(t) is int and t > 0 for t in [first, *samples])
            total += first + sum(samples)
            stats[key] = dict(median=samples[10], p95=samples[-2], maximum=samples[-1])
        assert stats == r["summary_ns"]
        diff = [a - b for a, b in zip(values["direct"], values["threads"], strict=True)]
        wins, ties = sum(d > 0 for d in diff), diff.count(0)
        assert wins == r["threads_faster"] and ties == r["ties"]
        better = all(stats["threads"][k] < stats["direct"][k] for k in ("median", "p95"))
        outcomes.append(dict(case=r["case"], summary_ns=stats, wins=wins, ties=ties,
                             faster_on_both=better))
    assert total <= (end - start).total_seconds() * 1e9
    consistent = all(r["faster_on_both"] for r in outcomes)
    assert consistent == archive["consistent_thread_advantage"]
    assert hashes == {name: version(name) for name in files}
    info = dict(synthetic=True, sources=hashes, baseline_decisions_rebuilt=189,
                final_decisions_rebuilt=189, paired_decision_digests=63, cases=outcomes,
                faster_on_both_everywhere=consistent, worker_wins=sum(r["wins"] for r in outcomes))
    print(write_once(HOME / "Paired.json", info))
    print("Consistent", consistent, "wins", info["worker_wins"], outcomes)


if __name__ == "__main__":
    main()
