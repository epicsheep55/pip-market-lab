"""Synthetic boundary tests. No historical prices, trades or network input."""
from decimal import Decimal as D
from pathlib import Path
import runpy

aggregate = runpy.run_path(str(Path(__file__).with_name("module.py")))["_aggregate"]


def sale(when, net):
    return dict(window="full", exit=when, credit=str(D(".6") + D(net)), debit=".6", net=net)


records = [
    sale("2025-08-01T00:00Z", ".003"),
    sale("2025-08-01T12:00Z", "-.003"),
    sale("2025-11-30T23:00Z", ".005"),
    sale("2025-12-01T00:00Z", "-.05"),
    sale("2026-04-01T00:00Z", ".000000000001"),
    sale("2026-08-01T00:00Z", "-.000000000002"),
    sale("2026-11-30T23:00Z", ".000000000002"),
]
months, blocks = aggregate(records)
assert len(months) == 16 and months["2025-08"] == (2, 0)
for label, n, up, empty, value in (("A", 3, 1, 2, ".005"), ("B", 1, 0, 3, "-.05"),
                                  ("C", 1, 1, 3, ".000000000001"), ("D", 2, 1, 2, "0")):
    item = blocks[label]
    assert (item["sales"], item["positive_months"], item["empty_months"]) == (n, up, empty)
    assert D(item["net"]) == D(value) and not item["prior_checked"]
assert all(b["empty_months"] == 4 and b["sales"] == 0 for b in aggregate([])[1].values())
for bad in (sale("2025-07-31T23:00Z", "0"), sale("2026-12-01T00:00Z", "0"),
            dict(records[0], net=".2"), dict(records[0], window="restart"),
            sale("2026-11-30T12:00", ".01")):
    try:
        aggregate([bad])
    except ValueError:
        pass
    else:
        raise AssertionError("invalid settlement accepted")
print("Four UTC blocks, empty ledger and five invalid inputs passed")
