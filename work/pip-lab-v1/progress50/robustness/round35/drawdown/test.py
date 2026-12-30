"""Synthetic net proceeds in cents. Run with Python 3.12 -B -I -S."""
from decimal import Decimal
from itertools import product
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def row(cents, symbol="SOL"):
    marks = {h: {"net": str(Decimal(c) / 100)} for h, c in zip((1, 4, 12, 24), cents)}
    return dict(symbol=symbol, marks=marks, net=marks[24]["net"])


def run(rows):
    value = analyze({("full", "kucoin", "0"): rows})["full|kucoin|0"]
    dumps(value, allow_nan=False)
    return value


for seq in product((-2, 0, 1, 3), repeat=4):
    result = run([row(seq)])
    summary = result["all"]
    best, end = max(seq[:3]), seq[3]
    assert summary == result["other"] and result["zec"]["n"] == 0
    assert summary["strong"] == int(best > 0)
    assert summary["lost"] == int(best > 0 >= end)
    assert summary["late_gains"] == int(best <= 0 < end)
    assert Decimal(summary["giveback"]) * 100 == (max(0, best - end) if best > 0 else 0)
    assert Decimal(summary["final_net"]) * 100 == end
    if best > 0:
        assert summary["peak_hours"][("1", "4", "12")[seq[:3].index(best)]] == 1

cohorts = run([row((3, 3, 0, -2), "ZEC"), row((0, 4, 4, 0), "ZEC"),
               row((0, 1, 5, 2)), row((1, 0, 0, 2)), row((1, 1, 1, 1)),
               row((-1, 0, -1, 2)), row((-1, -1, -1, -3))])
expected = {"lost": (2, -2, 9), "faded": (1, 2, 3), "improved": (1, 2, 0),
            "unchanged": (1, 1, 0), "never_positive": (2, -1, 0)}
for name, group in cohorts["all"]["groups"].items():
    assert (group["n"], Decimal(group["final_net"]) * 100,
            Decimal(group["giveback"]) * 100) == expected[name]
for key in ("n", "strong", "lost", "giveback", "final_net"):
    assert Decimal(cohorts["all"][key]) == sum(Decimal(cohorts[k][key]) for k in ("zec", "other"))
assert run([])["all"]["n"] == 0
for problem in ("missing", "infinite", "mismatch"):
    bad = row((1, 1, 1, 1))
    if problem == "missing":
        del bad["marks"][4]
    elif problem == "infinite":
        bad["marks"][12]["net"] = "Infinity"
    else:
        bad["net"] = "0"
    try:
        run([bad])
    except (KeyError, ValueError):
        continue
    raise AssertionError(problem)
print("256 paths, one mixed cohort, one empty cohort and 3 rejection checks passed")
