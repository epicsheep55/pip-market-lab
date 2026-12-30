"""Synthetic checks for signed settlements, empty months and calendar boundaries."""
from decimal import Decimal as D
from pathlib import Path
import runpy

lib = runpy.run_path(str(Path(__file__).with_name("module.py")))
monthly, block = lib["_monthly"], lib["_block"]
months = lib["CALENDAR"]["restart"]
archive = {m: dict(sales=str(n), net=str(value)) for m, n, value in
           zip(months, (1, 0, 2, 1), (".01", "0", "0", "-.015"), strict=True)}


def order(stamp, net):
    return dict(exit=stamp, credit=str(D(".6") + D(net)), debit=".6", net=net,
                gross=str(D(net) + D(".002")))


sales = [order("2026-08-01T00:00Z", ".01"), order("2026-10-01T00:00Z", "-.01"),
         order("2026-10-03T00:00Z", ".01"), order("2026-11-30T23:00Z", "-.015")]
sales[0]["entry"] = "2026-07-31T00:00Z"
verified = monthly(sales, archive, months)
result = block(archive, verified, months)
assert result == dict(n=4, net="-0.005", positive_months=1, losses=1, flat_months=1,
                      empty_months=1, losing_sales=2, count_months=4)
restart = dict(archive)
restart[months[0]] = dict(sales="0", net="0")
fresh = block(restart, monthly(sales[1:], restart, months), months)
assert fresh["n"] == 3 and fresh["net"] == "-0.015" and fresh["empty_months"] == 2
assert D(result["net"]) - D(fresh["net"]) == D(".01")
archive[months[0]].update(wins="1", gross=".012", cost=".002")
assert monthly(sales, archive, months) == verified

for fault in ("missing", "miscount", "amount", "cost", "duplicate", "cutoff", "net"):
    damaged = {k: v.copy() for k, v in archive.items()}
    examples = [s.copy() for s in sales]
    if fault == "missing":
        del damaged[months[1]]
    elif fault == "miscount":
        damaged[months[1]]["sales"] = "1"
    elif fault == "amount":
        damaged[months[2]]["net"] = ".000000000001"
    elif fault == "cost":
        damaged[months[0]]["cost"] = "0"
    elif fault == "duplicate":
        examples.append(examples[-1])
    elif fault == "cutoff":
        examples[-1]["exit"] = "2026-12-01T00:00Z"
    else:
        examples[1]["credit"] = ".6"
    try:
        monthly(examples, damaged, months)
    except ValueError:
        pass
    else:
        raise AssertionError(fault)
print("Full and restart boundary, both table formats and seven corruptions passed")
