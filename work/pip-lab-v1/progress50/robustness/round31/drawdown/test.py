"""Independent enumeration on synthetic calendars. Python 3.12 -B -I -S."""
from datetime import datetime, timedelta
from itertools import product
from math import comb
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import build


def stamp(hour):
    return (datetime(2026, 8, 31) + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%MZ")


def trade(decision, sale, coin):
    return {"decision": stamp(decision), "exit": stamp(sale), "symbol": coin}


def label(row):
    return row["decision"][:7], row["symbol"]


def paths(rows):
    # Binary order independently specifies the skip-first reference ordering.
    for bits in product((0, 1), repeat=len(rows)):
        path = tuple(i for i, b in enumerate(bits) if b)
        if all(rows[i]["exit"] < rows[j]["decision"] for i, j in zip(path, path[1:])):
            yield path


def verify(rows, target, design):
    expected = [p for p in paths(rows) if len(p) == len(target)
                and (design == "count" or [label(rows[i]) for i in p] == list(map(label, target)))]
    decoder = build(rows, target, design)
    assert decoder.total == len(expected)
    assert [decoder.unrank(r) for r in range(decoder.total)] == expected
    for bad in (-1, decoder.total):
        try:
            decoder.unrank(bad)
        except ValueError:
            continue
        raise AssertionError("accepted invalid rank")
    return len(expected)


calendar = [trade(0, 12, "A"), trade(6, 31, "B"), trade(12, 17, "A"),
            trade(18, 24, "A"), trade(24, 49, "A"), trade(30, 34, "B"),
            trade(36, 61, "A")]
cases = decoded = 0
for design in ("count", "ordered"):
    for bits in product((0, 1), repeat=len(calendar)):
        target = [row for row, b in zip(calendar, bits) if b]
        decoded += verify(calendar, target, design)
        cases += 1
    for rows, target in [([], []), ([], calendar[:1]), (calendar[:1], []),
                         (calendar, [trade(0, 1, "C")]),
                         ([trade(0, 6, "A"), trade(6, 7, "A")], calendar[:2])]:
        decoded += verify(rows, target, design)
        cases += 1

large = [trade(2 * i, 2 * i + 1, "A") for i in range(400)]
support = build(large, large[:97], "count")
assert support.total == comb(400, 97)
assert support.unrank(0) == tuple(range(303, 400))
assert support.unrank(support.total - 1) == tuple(range(97))
print(cases, "tiny cases,", decoded, "decoded ranks and one large exact count passed")
