"""Verify supplied fixed weights against the sealed inputs without optimizing them."""
from collections import defaultdict
from fractions import Fraction as F
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import check

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
seal = check.checked(here / "Certificate.json", "79c8ae3d55ee002be53719b8e6b3d781bf8effccd03e80d976ad1c964018897c")
for name, expected in json.loads(seal.read_bytes()).items():
    check.checked(here / name, expected)
check.load_receipts()
result = json.loads(check.checked(check.ROOT / "mix/Result.json",
    "0ba69d1f4a626ba084e076cc031f3109e6cac0940569d4e868e1895640d850db").read_bytes())
scenarios = ("full", "BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
totals = defaultdict(lambda: dict.fromkeys(scenarios, 0))
for (fee, name), sale in check.rows("Sales.csv"):
    if name == "affordable/usual":
        continue
    ledger = totals[fee, name.replace("affordable/", "additional/")]
    assert sale["symbol"] in scenarios[1:]
    gain = check.money(sale["credit"]) - check.money(sale["debit"])
    for removed in scenarios:
        if removed != sale["symbol"]:
            ledger[removed] += gain
assert len(totals) == result["count"] == 112


def split(raw):
    left = F(raw)
    right = 1 - left
    assert left >= 0 and right >= 0 and left + right == 1
    return left, right


def rounded(q, digits=15):
    n = round(q * 10**digits)
    return check.fmt(n, digits)


assert set(result["tests"]) == set(map(str, check.SETTINGS))
for fee in check.SETTINGS:
    test = result["tests"][str(fee)]
    lower, upper = F(test["lower"]), F(test["upper"])
    z, s = split(test["weight_zec"])
    a, b = split(test["first_weight"])
    first, second = test["pair"]
    assert first != second and set(test["checks"]) == set(scenarios)
    outcomes = {k: v for (f, k), v in totals.items() if f == fee}
    assert len(outcomes) == 28
    weighted = {k: (z * v["ZEC"] + s * v["SOL"]) / check.UNIT for k, v in outcomes.items()}
    assert all(score <= upper for score in weighted.values())
    assert set(k for k, score in weighted.items() if score == upper) == set(test["at_bound"])
    assert max(weighted.values()) == upper
    simple = {k: F(95 * v["ZEC"] + 5 * v["SOL"], 100 * check.UNIT) for k, v in outcomes.items()}
    assert simple[test["highest_at_simple"]] == max(simple.values()) == F(test["simple"])
    pair = {coin: (a * outcomes[first][coin] + b * outcomes[second][coin]) / check.UNIT
            for coin in scenarios}
    assert all(value == F(test["checks"][coin]) and value >= lower for coin, value in pair.items())
    assert min(pair.values()) == lower <= upper
    assert (upper == lower) == test["achieved"]
    assert (upper <= 0) == test["proves_no_positive_average"]
    print(fee, "lower", rounded(lower), "upper", rounded(upper), "gap", rounded(upper - lower),
          "worst", [k for k in pair if pair[k] == lower], "exact gap", upper - lower)
print("Verified 8 weight pairs, 112 upper comparisons and 32 witness values.")
