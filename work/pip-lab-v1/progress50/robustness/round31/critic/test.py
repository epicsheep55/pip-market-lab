"""Run with Python 3.12 -B -I -S. Synthetic dates only."""
from datetime import UTC, datetime, timedelta
from itertools import product
from math import comb
from pathlib import Path
from runpy import run_path
import sys

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]
anchor = datetime(2025, 8, 31, tzinfo=UTC)


def stamp(h):
    return (anchor + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00Z")


def row(start, end, symbol):
    return dict(decision=stamp(start), entry=stamp(start+1), exit=stamp(end),
                symbol=symbol, status="ok", feed="a", micro="0")


def peers(records, indices):
    return [dict(records[i]) for i in indices]


def label(records, indices):
    return [(records[i]["decision"][:7], records[i]["symbol"]) for i in indices]


def exhaustive(records):
    # Independent enumeration follows the actual skip/take bit order. No
    # calculation uses the number of schedules in another subproblem.
    feasible = []
    for bits in product((0, 1), repeat=len(records)):
        indices = tuple(i for i, bit in enumerate(bits) if bit)
        if all(records[i]["exit"] < records[j]["decision"]
               for i, j in zip(indices, indices[1:])):
            feasible.append(indices)
    counts = ranks = 0
    for actual in feasible:
        for design in ("count", "ordered"):
            accepted = [p for p in feasible if len(p) == len(actual) and
                        (design == "count" or label(records, p) == label(records, actual))]
            examples = list(enumerate(accepted))
            summary = analyze(records, peers(records, actual), design, examples)
            assert summary == {"total": len(accepted)}
            counts += 1
            ranks += len(examples)
    print(len(feasible), "compatible schedules,", counts, "support checks,", ranks, "exact rank checks")


def malformed(records):
    selected = peers(records, (0,))
    probes = [
        (records, selected, "bad", []),
        (records, selected, "count", [(-1, (0,))]),
        (records, selected, "count", [(len(records), (0,))]),
        (records, selected, "count", [(0, (0,))]),
        (records, selected, "count", [(0, (False,))]),
        (records, selected, "count", [(0, (len(records),))]),
        (records, selected, "count", [(0, ())]),
        (records, selected, "ordered", [(0, (1,))]),  # wrong coin
        (records, selected, "ordered", [(0, (4,))]),  # wrong month
        (records, peers(records, (1, 4)), "count", [(0, (0, 2))]),  # same sale hour
        (records, peers(records, (1, 4)), "count", [(0, (1, 1))]),
        (records, peers(records, (0, 2)), "count", []),
        (records, peers(records, (4, 1)), "count", []),
        (records[::-1], selected, "ordered", []),
        (records[:1]+records, selected, "count", []),
        (records[1:], selected, "count", []),
        (records, [selected[0] | {"exit": stamp(11)}], "count", []),
        (records, [selected[0] | {"symbol": "SOL"}], "ordered", []),
    ]
    for patch in ({"status":"close"}, {"exit":stamp(0)}, {"micro":"200"},
                  {"decision":"bad"}, {"entry":stamp(15)}, {"symbol":""}):
        probes.append(([records[0] | patch]+records[1:], selected, "count", []))
    for i, args in enumerate(probes):
        try:
            analyze(*args)
        except ValueError:
            continue
        raise AssertionError(("Invalid case accepted", i))
    print(len(probes), "bad inputs, appointments or ranks rejected")


def large():
    records = [row(i*30, i*30+25, "BTC") for i in range(140)]
    for count in (14, 97):
        total = comb(140, count)
        first, last = tuple(range(140-count, 140)), tuple(range(count))
        examples = [(0, first), (total-1, last)]
        assert analyze(records, peers(records, last), "count", examples) == {"total": total}
    print("Two exact binomial counts and four endpoint ranks passed")


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    rows = [row(0,12,"BTC"), row(6,8,"ETH"), row(12,13,"BTC"), row(18,43,"ETH"),
            row(24,25,"BTC"), row(30,36,"BTC"), row(36,38,"ETH"), row(42,46,"BTC")]
    exhaustive(rows)
    malformed(rows)
    large()
