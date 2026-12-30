"""Exact accounting control on previously recorded sales. No nominations or new fills."""
import json
import sys
from decimal import Decimal as D, getcontext
from hashlib import sha256
from itertools import combinations
from math import comb
from pathlib import Path

if sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode or not __debug__:
    raise SystemExit("Run Python 3.12 -B without optimization.")
getcontext().prec = 60
folder = Path(__file__).resolve().parents[3] / "runs/brief29/margin"
source = (folder / "Summary.json").read_bytes()
assert sha256(source).hexdigest() == "7e280940147d4a9eb04e93465fb05ef018fd767c2675f8f671aab4ddaa2e578a"
summary = json.loads(source)
raw = (folder / "Lots.json").read_bytes()
assert sha256(raw).hexdigest() == summary["log"]
lots = json.loads(raw)


def reconcile(key):
    fee, cash, gains = D(key) / 1_000_000, D(8), []
    report = summary["costs"][key]
    assert not report["skipped"].get("missing_entry")
    last = ""
    for decision, _, entry, exit_at, why, *numbers in lots[key]["active"]:
        units, buy, sale, debit, credit, net, settled = map(D, numbers)
        assert last < decision < entry <= exit_at and why in ("stop", "time")
        assert D(".42") <= units * buy < debit <= min(D(".62"), cash / 10)
        assert debit == units * buy * D("1.001") + fee
        assert credit == units * sale * D(".999") - fee
        assert net == credit - debit and cash + net == settled
        cash, last = settled, exit_at
        gains.append(net)
    assert len(gains) == report["sales"] == 266 and cash == D(report["cash"])
    return gains


def control(key):
    gains = reconcile(key)
    n, total = len(gains), sum(gains)
    # Uniform sampling without replacement. Cross multiply to check both
    # moment formulas exactly against every possible pair of omissions.
    spread = n * sum(x*x for x in gains) - total*total
    k, count = n - 2, comb(n, 2)
    first = second = D(0)
    improved = positive = 0
    for a, b in combinations(gains, 2):
        y = total - a - b
        first += y
        second += y*y
        improved += y > total
        positive += y > 0
    assert first * n == count * k * total
    assert (second*count - first*first) * n*n*(n-1) == count**2 * k*(n-k)*spread
    print(f"{key} microdollars per side: {8+total} original, {count} pairs, "
          f"{improved} improved, {positive} positive")
    k = 100
    mean = k * total / n
    sd = (k * (n-k) * spread / (n*n*(n-1))).sqrt()
    print(f"{k} kept: mean net {mean:+.8f}, SD {sd:.8f}")


assert [t[:5] for t in lots["0"]["active"]] == [t[:5] for t in lots["200"]["active"]]
for scenario in ("0", "200"):
    control(scenario)
print("7 checks passed: one aligned calendar, two ledger reconciliations, four moment checks.")
