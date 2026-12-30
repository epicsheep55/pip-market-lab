"""Synthetic edge checks. Pass --verify to read the sealed PIP-388 archive."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import runpy
import sys

lib = runpy.run_path(str(Path(__file__).with_name("module.py")))
before, check, window = (lib[k] for k in ("_cash_before", "_check_month", "_window"))
rows = [
    dict(entry="2025-09-30T00:00Z", exit="2025-10-01T00:00Z", symbol="A", debit=".6", credit=".7"),
    dict(entry="2025-10-31T07:00Z", exit="2025-11-01T07:00Z", symbol="B", debit=".5", credit=".4"),
]
start, end = "2025-10-01T00:00Z", "2025-11-01T00:00Z"
assert before(rows, start) == (D("7.4"), D(".6"), "A")
assert before(rows, end) == (D("7.6"), D(".5"), "B")
assert before(rows, rows[0]["entry"]) == (D(8), D(0), "")
record = dict(days=31, reviews=124, signals=1, refused_close=0, refused_open=0, busy=0, late=0,
              buys=1, sales=1, debits=".5", credits=".7", net=".1", debit_in=".6", debit_out=".5",
              carried_in="A", carried_out="B", cash_start="7.4", cash_end="7.6", no_signals=0,
              no_buys=0, no_sales=0, fully_idle=0, active_no_sales=0, active_loss=0)
month = {"new_" + k: str(v) for k, v in record.items()}
counts = Counter(blank=123, bought=1)
check(rows, month, counts, start, end)
for field in month:
    try:
        check(rows, dict(month, **{field: "1234"}), counts, start, end)
    except ValueError:
        pass
    else:
        raise AssertionError(field)

def carry(net, sales, cash_in, cash_out, debit_in, debit_out, incoming, outgoing):
    return dict(new_net=net, new_sales=sales, new_cash_start=cash_in, new_cash_end=cash_out,
                new_debit_in=debit_in, new_debit_out=debit_out, new_carried_in=incoming,
                new_carried_out=outgoing)


incoming = carry("-.1", "1", "7.6", "8", ".5", "0", "B", "")
idle = carry("0", "0", "8", "8", "0", "0", "", "")
outgoing = carry("0", "0", "8", "7.5", "0", ".5", "", "C")
result = window([month, incoming, idle, outgoing])
assert result["n"] == 2 and result["up_months"] == 1
assert D(result["net"]) == 0 and D(result["cash_change"]) == D(".1")
for damaged in ([month, incoming, idle], [month, idle, incoming, outgoing],
                [month, incoming, idle, dict(outgoing, new_cash_end="8")]):
    try:
        window(damaged)
    except ValueError:
        pass
    else:
        raise AssertionError("boundary error accepted")
print("Synthetic edges, monthly fields and damaged windows passed", len(month))
if "--verify" in sys.argv:
    cases = lib["_groups"](lib["_inputs"](), "Sales.csv")
    result = lib["analyze"](cases)
    windows = [v for group in result.values() for v in group.values()]
    assert len(windows) == 52
    print("Sales, windows, incoming, outgoing, change different from net",
          sum(map(len, cases.values())), len(windows), sum(D(w["debit_in"]) > 0 for w in windows),
          sum(D(w["debit_out"]) > 0 for w in windows), sum(D(w["cash_change"]) != D(w["net"]) for w in windows))
