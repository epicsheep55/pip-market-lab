"""Read-only fixed-window checks. Python 3.12 -B -I -S."""
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

module = run_path(str(Path(__file__).with_name("module.py")))
start = datetime.fromisoformat("2026-08-19T02:00:00Z")
account = dict(missing="0", unresolved="0", outstanding_debit="0", sales="4", cash="8.02")
rows = []
balance = D(8)
for exit_time, net in (("19T01", ".01"), ("19T02", ".03"), ("26T01", "-.06"), ("26T02", ".04")):
    balance += D(net)
    rows.append(dict(symbol="ETH", entry="2026-08-18T23:00Z", exit=f"2026-08-{exit_time}:00Z",
                     net=net, debit=".50", credit=str(D(".50") + D(net)), settled=str(balance)))
sample = module["_subtract"](account, rows, start)
assert [m["exit"] for m in sample["members"]] == ["2026-08-19T02:00Z", "2026-08-26T01:00Z"]
assert sample["count"] == 2 and D(sample["net"]) == D("-.03")
assert D(sample["remaining"]) == D("8.05")
try:
    module["_subtract"](dict(account, unresolved="1"), rows, start)
except ValueError:
    pass
else:
    raise AssertionError("Unresolved sale accepted")
result = module["analyze"]()
assert len(result) == 8
assert {key for key, v in result.items() if D(v["remaining"]) > 8} == {k for k in result if k.startswith("full|")}
print("4 synthetic checks and 2 archived result checks passed")
