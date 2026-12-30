"""Synthetic tests only. Python 3.12 -B -I -S."""
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def sale(date, coin, cents):
    net = D(cents) / 100
    return dict(symbol=coin, exit=date + "T00:00Z", net=str(net),
                debit=".50", credit=str(D(".50") + net))


def check(rows):
    return json.loads(json.dumps(analyze({("daily", "kucoin", "0"): rows})))["daily|kucoin|0"]


rows = [sale("2025-08-01", "ZEC", 35), sale("2025-12-01", "ZEC", -8),
        sale("2025-12-03", "SOL", 7), sale("2026-04-01", "BTC", 5),
        sale("2026-04-03", "ETH", 5), sale("2026-08-01", "ZEC", -2)]
out = check(rows)
a, b, c, d = (out[key] for key in "ABCD")
assert not a["switched"] and D(a["difference"]) == 0 and a["full_coin"] == "ZEC"
assert b["local_coin"] == "SOL" and b["switched"] == 1
assert D(b["fixed_residual"]) == D(".07") and D(b["local_residual"]) == D("-.08")
assert D(b["difference"]) == D(".15") and D(b["loss_addback"]) == D(".08")
assert b["positive_changed"] == b["sign_changed"] == 1
assert c["local_coin"] == "BTC" and D(c["difference"]) == D(".05")
assert d["local_coin"] == "" and d["sign_changed"] == 1 and d["positive_changed"] == 0
assert d["fixed_residual"] == "0" and D(d["local_residual"]) == D("-.02")
assert check(rows[::-1]) == out
missing = check([sale("2025-08-01", "SOL", 5), sale("2025-12-01", "SOL", -5)])
assert missing["A"]["full_coin"] == "" and missing["A"]["local_coin"] == "SOL"
assert missing["C"]["local_coin"] == "" and missing["C"]["switched"] == 0
assert check([sale("2025-08-01", "XRP", 3), sale("2025-12-01", "BNB", 3)])["A"]["full_coin"] == "BNB"
for bad in (sale("2026-12-01", "SOL", 2), dict(rows[0], credit="0.51")):
    try:
        check([bad])
    except ValueError:
        continue
    raise AssertionError("Malformed sale admitted")
print("12 comparison checks and 2 rejection checks passed")
