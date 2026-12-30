"""Invented trades. Run with Python 3.12 -B -I -S."""
import json
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def trade(start, end, net):
    return dict(entry=start + ":00Z", exit=end + ":00Z", symbol="ETH", debit="0.50",
                credit=str(D(".50") + D(net)), net=net)


def run(rows, window="full"):
    key = ("daily", window, "kucoin", "0")
    return json.loads(json.dumps(analyze({key: rows})))["|".join(key)]


a = trade("2026-08-20T01", "2026-08-21T01", ".20")
b = trade("2026-08-31T19", "2026-09-01T00", ".30")
c = trade("2026-09-05T01", "2026-09-06T01", "-.10")
d = trade("2025-12-31T07", "2026-01-01T07", "-.30")
e = trade("2026-10-31T01", "2026-11-01T01", ".20")
case = run([a, b, c], "restart")
assert case["cross_month"] == 1 and D(case["moved_net"]) == D(".30")
assert case["exit_month"] == case["entry_month"] == "2026-08"
assert D(case["exit_remaining"]) == D(".20") and D(case["entry_remaining"]) == D("-.10")
assert case["sign_change"] and not case["month_change"]
zero = run([a, b])
assert D(zero["entry_remaining"]) == 0 and zero["sign_change"] and zero["month_change"]
year = run([dict(d, net=".30", credit=".80")])
assert year["entry_month"] == "2025-12" and year["exit_month"] == "2026-01" and not year["sign_change"]
cancel = run([d, b])
assert cancel["cross_month"] == 2 and D(cancel["moved_net"]) == 0 and len(cancel["moves"]) == 2
loss = run([d, c])
assert loss["exit_month"] == loss["entry_month"] == "" and D(loss["entry_remaining"]) == D("-.40")
assert run([a, e])["exit_month"] == run([a, e])["entry_month"] == "2026-08"
assert run([])["exit_month"] == "" and D(run([])["entry_remaining"]) == 0
for rows, window in [([d], "restart"), ([dict(b, credit=".81")], "full"),
                     ([dict(b, exit="2026-09-01T00:00+02:00")], "full"),
                     ([dict(b, exit="2026-08-31T18:00Z")], "full"),
                     ([dict(b, exit="2026-09-01T00:30Z")], "full")]:
    try:
        run(rows, window)
    except ValueError:
        continue
    raise AssertionError("Invalid synthetic trade admitted")
print("10 comparison checks and 5 rejection checks passed")
