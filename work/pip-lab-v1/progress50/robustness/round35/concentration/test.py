import csv
import json
import runpy
import sys
from decimal import Decimal as D
from pathlib import Path

module = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze = module["analyze"]


def make(case, index, symbol, price, stop=False):
    w, f, m = case
    extra = D(m) / 1000000
    debit = D(".4999995") + extra
    marks = {}
    for h in module["HOURS"]:
        hit = stop and h >= 4
        sale = D(".84") if hit else D(price)
        credit = sale * D(".4995") - extra
        marks[h] = dict(exit="t3" if hit else f"t{h}", reason="stop" if hit else "time",
                        sell=str(sale), credit=str(credit), net=str(credit-debit),
                        gross=str((sale - D(".996")) / 2))
    return dict(window=w, signal=f, execution=f, mode="daily", micro=m, decision=str(index),
                symbol=symbol, buy=".999", units=".5", debit=str(debit), marks=marks, **marks[24])


def cohorts():
    return {k: [make(k, 1, "ZEC", "1.060", True), make(k, 2, "ETH", ".996"),
                make(k, 3, "BTC", "1.001"), make(k, 4, "SOL", ".960")]
            for k in module["CASES"]}


out = json.loads(json.dumps(analyze(cohorts())))
assert len(out) == 8
for key, group in out.items():
    t = group["1"]["all"]
    assert (t["count"], t["gross_positive"], t["gross_negative"], t["gross_flat"]) == (4, 2, 1, 1)
    assert t["erased"] == 1 and t["net_positive"] == 1
    assert D(t["gross"]) == D(".0165")
    assert D(t["adverse_and_rounding"]) == D(".006")
    assert D(t["buy_commissions"]) == D(".001998")
    assert D(t["sell_commissions"]) == D(".0020085")
    assert D(t["loss_from_price"]) == D(".018")
    assert D(t["erased_gross"]) == D(".0025")
    assert group["4"] == group["12"] == group["24"]
    assert group["1"]["other"] == group["24"]["other"]
    assert D(group["24"]["zec"]["gross"]) == D("-.078")
    if key.endswith("|0"):
        assert t["net_zero"] == 1 and D(t["net"]) == D(".0064935")
        assert D(t["loss_from_costs"]) == D(".004977")
        assert D(t["erased_loss"]) == 0
    else:
        assert t["net_zero"] == 0 and D(t["net"]) == D(".0048935")
        assert D(t["loss_from_costs"]) == D(".006177")
        assert D(t["erased_loss"]) == D(".0004")
        assert D(t["fixed"]) == D(".0016")

faults = ("missing case", "duplicate", "micro", "debit", "endpoint", "stop",
          "missing mark", "sell", "credit", "gross", "net", "mixed")
for fault in faults:
    data = cohorts()
    key = module["CASES"][0]
    row = data[key][0]
    if fault == "missing case":
        del data[key]
    elif fault == "duplicate":
        data[key].append(row)
    elif fault in ("micro", "debit"):
        row[fault] = "2"
    elif fault == "endpoint":
        row["exit"] = "other"
    elif fault == "stop":
        row["marks"][12]["exit"] = "later"
    elif fault == "missing mark":
        del row["marks"][4]
    elif fault == "mixed":
        row["mode"] = "continuation"
    else:
        row["marks"][1][fault] = "-1"
    try:
        analyze(data)
    except ValueError:
        continue
    raise AssertionError(fault)
print(f"{len(faults) + 1} synthetic scenarios passed across eight case labels")

if "--daily" in sys.argv:
    source = Path(__file__).resolve().parents[3] / "source"

    def matched(name):
        with (source / name).open(newline="", encoding="utf-8") as f:
            return [r for r in csv.DictReader(f) if r["mode"] == "daily" and
                    r["signal"] == r["execution"]]

    def case(r):
        return r["window"], r["signal"], r["micro"]

    accounts, sales = matched("Accounts.csv"), matched("Sales.csv")
    assert len(accounts) == 8 and {case(a) for a in accounts} == set(module["CASES"])
    assert len(sales) == sum(int(a["sales"]) for a in accounts)
    for a in accounts:
        full = [r for r in sales if case(r) == case(a)]
        assert len(full) == int(a["sales"])
        for name, rows in (("all", full), ("other", [r for r in full if r["symbol"] != "ZEC"])):
            gross = sum(D(r["gross"]) for r in rows)
            net = sum(D(r["credit"]) - D(r["debit"]) for r in rows)
            assert net == sum(D(r["net"]) for r in rows)
            if name == "all":
                assert gross == D(a["gross"]) and gross - net == D(a["cost"])
                assert net == D(a["cash"]) - 8
            else:
                assert net == D(a["no_zec"]) - 8
            erased = sum(D(r["gross"]) > 0 and D(r["net"]) <= 0 for r in rows)
            print(case(a), name, len(rows), gross, gross-net, net, erased)
