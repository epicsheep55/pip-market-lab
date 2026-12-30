"""Synthetic 168-hour flow and corrupted settlement checks. Python 3.12 -B -I -S."""
from copy import deepcopy
from decimal import Decimal as D
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


key = ("24", "full", "kucoin", "0")
dates = ["2025-08-01T23:00Z", "2025-08-02T00:00Z", "2025-08-04T00:00Z",
         "2025-08-08T23:00Z", "2025-08-09T00:00Z"]


def inputs(gains):
    rows, cash = [], D(8)
    for t, value in zip(dates, gains, strict=True):
        cash += D(value)
        rows.append(dict(exit=t, debit=".50", credit=str(D(".50") + D(value)),
                         net=value, settled=str(cash)))
    case = dict(sales=rows, cash=str(cash), account=dict(cash=str(cash), sales="5"))
    best = dict(start=dates[1], end=dates[4], net=str(sum(map(D, gains[1:4]))), count=3, ties=1)
    return case, best


def run(case, best):
    value = analyze({key: case}, {key: best})["|".join(key)]
    dumps(value, allow_nan=False)
    return value


case, best = inputs([".04", ".20", "-.06", "0", ".02"])
check = run(case, best)
assert [check[x] for x in ("wins", "losses", "flat", "removed_n", "kept_n")] == [1, 1, 1, 3, 2]
assert D(check["removed_debits"]) == D("1.50") and D(check["removed_credits"]) == D("1.64")
assert D(check["kept_cash"]) == D("8.06") and D(check["winners_only_cash"]) == D(8)
assert check["pass_whole"] and check["pass_changed"] and not check["pass_winners_only"]
for loss, passes in (("-.01", True), ("-.10", False), ("0", True)):
    x = run(*inputs([".04", ".20", loss, ".02", ".02"]))
    assert x["pass_winners_only"] == passes and x["pass_changed"] != passes
assert not run(*inputs(["-.04", ".20", "-.06", "0", ".02"]))["pass_changed"]
for field in ("settled", "net", "credit", "debit", "cash", "count", "interval_net"):
    bad, wrong = deepcopy(case), best.copy()
    if field in ("count", "interval_net"):
        wrong["count" if field == "count" else "net"] = "9"
    elif field == "cash":
        bad["account"]["cash"] = "9"
    else:
        bad["sales"][2][field] = "9"
    try:
        run(bad, wrong)
    except ValueError:
        continue
    raise AssertionError(field)
print("5 synthetic comparisons and 7 corrupted ledger checks passed")
