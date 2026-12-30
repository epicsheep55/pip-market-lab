"""Exact checks against invented schedules. Run python -B -I -S test_moments.py."""
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from itertools import product
from pathlib import Path
from runpy import run_path
import sys

analyze = run_path(str(Path(__file__).with_name("moments.py")))["analyze"]
UNIT = 10**12
CENT = UNIT // 100


def example(start, end, symbol, gain):
    def time(hour):
        return (datetime(2025, 8, 31, tzinfo=UTC) + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:00Z")
    net = Decimal(gain) / UNIT
    return dict(decision=time(start), exit=time(end), symbol=symbol, net=str(net),
                credit=str(Decimal(".5") + net), debit="0.5")


def brute():
    layout = [(0, 12, "BTC"), (6, 8, "ETH"), (12, 13, "BTC"), (18, 43, "ETH"),
              (24, 25, "BTC"), (30, 36, "BTC"), (36, 38, "ETH"), (42, 46, "BTC")]
    sets = []
    for mask in product((False, True), repeat=len(layout)):
        schedule = tuple(i for i, x in enumerate(mask) if x)
        if all(layout[i][1] < layout[j][0] for i, j in zip(schedule, schedule[1:])):
            sets.append(schedule)
    checks = 0
    for offset in range(8):
        gains = [(i-offset)*CENT + (1 if i % 2 else -1) for i in range(8)]
        rows = [example(*entry, gain) for entry, gain in zip(layout, gains)]
        labels = {p: [(rows[i]["decision"][:7], rows[i]["symbol"]) for i in p] for p in sets}
        for target in sets:
            for mode in ("count", "ordered"):
                matching = [p for p in sets if len(p) == len(target)
                            and (mode == "count" or labels[p] == labels[target])]
                net = before = 0
                for p in matching:
                    cumulative = 0
                    for i in p:
                        before = min(before, cumulative)
                        cumulative += gains[i]
                    net += cumulative
                expected = {"total": len(matching), "sum_net": net, "min_pre": before}
                got = analyze(rows, [rows[i] for i in target], mode)
                assert got == expected, (target, mode, expected, got)
                checks += 1
    return checks


def edges():
    # Taking the second row prevents any third purchase. Its loss cannot
    # enter the three-position result. The last loss never precedes a buy.
    rows = [example(start, end, "BTC", n*CENT) for start, end, n in
            [(0, 1, -10), (6, 25, -45), (12, 13, 10), (18, 19, -40)]]
    assert analyze(rows, [rows[i] for i in (0, 2, 3)], "count") == {
        "total": 1, "sum_net": -40*CENT, "min_pre": -10*CENT}
    # Exactly $6.20 before the last buy and the two adjacent trillionths.
    for delta in (-1, 0, 1):
        rows = [example(i*30, i*30+25, "SOL", -45*CENT+(delta if not i else 0)) for i in range(5)]
        got = analyze(rows, rows, "ordered")
        assert got == {"total": 1, "sum_net": -225*CENT+delta, "min_pre": -180*CENT+delta}
        assert (8*UNIT + got["min_pre"] >= 620*CENT) == (delta >= 0)
    return 4


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
    assert sys.flags.isolated and sys.flags.no_site
    print(brute(), "exhaustive schedule checks,", edges(), "completion and funding boundaries")
