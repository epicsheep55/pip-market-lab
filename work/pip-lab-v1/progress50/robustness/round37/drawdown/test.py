"""Synthetic raw price changes. Run with Python 3.12 -B -I -S."""
from decimal import Decimal as D
from itertools import product
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def trade(delay, holding, symbol="SOL", units=".25"):
    return dict(symbol=symbol, units=units, c1="20", o1=str(20 + delay),
                marks={1: dict(raw_exit=str(20 + delay + holding), reason="stop",
                               sell="0.1", net="-99")})


def group(rows):
    value = analyze({("full", "kucoin", "0"): rows})["full|kucoin|0"]
    dumps(value, allow_nan=False)
    return value


names = {-2: "down", -1: "down", 0: "flat", 1: "up", 2: "up"}
for a, b in product(names, repeat=2):
    r = group([trade(a, b)])["all"]
    cell = r["matrix"][names[a] + "_to_" + names[b]]
    assert cell["n"] == sum(x["n"] for x in r["matrix"].values()) == 1
    assert D(cell["delay"]) * 4 == a and D(cell["holding"]) * 4 == b
    assert r["forward"] == int(a > 0 and b <= 0)
    assert r["reverse"] == int(a <= 0 and b > 0)
    assert D(r["erased"]) * 4 == max(0, max(0, a) - max(0, a + b))
    assert r["fully_erased"] == int(a > 0 and a + b <= 0)
    assert D(r["recovered"]) * 4 == (max(0, -a - max(0, -a - b)) if a < 0 else 0)

mix = group([trade(2, -1), trade(1, -2, "ZEC", ".50"), trade(1, 0),
             trade(0, 1), trade(-2, 1, "ZEC"), trade(1, 1)])
for field in ("n", "forward", "reverse", "positive_delay", "erased", "fully_erased", "recovered"):
    assert D(mix["all"][field]) == D(mix["zec"][field]) + D(mix["other"][field])
assert mix["all"]["forward"] == 3 and mix["all"]["reverse"] == 2
assert D(mix["all"]["forward_dollars"]["holding"]) == D("-1.25")
assert D(mix["all"]["reverse_dollars"]["delay"]) == D("-.5")
assert D(mix["all"]["erased"]) == D(".75")
assert group([])["all"]["n"] == 0
for bad in ("0", "NaN", "-1"):
    row = trade(1, 1)
    row["marks"][1]["raw_exit"] = bad
    try:
        group([row])
    except ValueError:
        continue
    raise AssertionError(bad)
print("25 price paths, one mixed cohort, one empty cohort and 3 invalid prices passed")
