"""Check paired arithmetic using synthetic amounts, in thousandths of a dollar."""
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import json
import runpy

analyze = runpy.run_path(str(Path(__file__).with_name("module.py")))["analyze"]
case = ("full", "kucoin", "0")


def row(symbol, amounts, stop=None):
    records = {}
    for h, (net, gross) in zip((1, 4, 12, 24), amounts, strict=True):
        stopped = stop is not None and h >= stop
        records[h] = dict(exit=str(stop if stopped else h), reason="stop" if stopped else "time",
                          sell=str(D(600 + net) / 1000), credit=str(D(600 + net) / 1000),
                          net=str(D(net) / 1000), gross=str(D(gross) / 1000))
    return dict(decision=symbol + "_decision", symbol=symbol, debit="0.60", marks=records)


rows = [row("ZEC", [(20, 30), (-10, 10), (0, 10), (10, 20)]),
        row("BTC", [(0, 10), (20, 25), (-100, -90), (-100, -90)], stop=8),
        row("ETH", [(-20, -10), (-20, -10), (10, 20), (0, 10)]),
        row("XRP", [(10, 20)] * 4)]
report = json.loads(json.dumps(analyze({case: rows})))["|".join(case)]
assert set(report) == {"1-4", "4-12", "12-24", "1-24", "4-24"}
first = report["1-4"]["all"]
assert (first["improving"], first["fading"], first["tied"]) == (1, 1, 2)
assert [first[k] for k in ("positive_to_nonpositive", "recoveries",
                           "stayed_positive", "stayed_nonpositive")] == [1] * 4
assert [D(first[k]) for k in ("delta", "gross_delta", "cost_delta")] == [D("-.01"), D("-.005"), D(".005")]
assert report["12-24"]["zec"]["recoveries"] == 1
assert report["12-24"]["other"]["positive_to_nonpositive"] == 1
assert report["12-24"]["other"]["tied"] == 2
assert analyze({case: rows[1:]})["|".join(case)]["1-4"]["zec"]["count"] == 0
for groups in report.values():
    for field in groups["all"]:
        assert D(groups["all"][field]) == D(groups["zec"][field]) + D(groups["other"][field])
for cohort in ("all", "zec", "other"):
    for name in ("delta", "gross_delta", "cost_delta"):
        total = sum(D(report[k][cohort][name]) for k in ("1-4", "4-12", "12-24"))
        assert D(report["1-24"][cohort][name]) == total
        assert D(report["4-24"][cohort][name]) == total - D(report["1-4"][cohort][name])
for fault in ("duplicate", "missing", "credit", "stop"):
    altered = deepcopy(rows)
    if fault == "duplicate":
        altered.append(rows[0])
    elif fault == "missing":
        del altered[2]["marks"][12]
    elif fault == "credit":
        altered[0]["marks"][1]["credit"] = "0.7"
    else:
        altered[1]["marks"][24]["exit"] = "24"
    try:
        analyze({case: altered})
    except (KeyError, ValueError):
        pass
    else:
        raise AssertionError(fault)
print("Passed 5 intervals x 3 cohorts, empty subgroup and 4 damaged inputs")
