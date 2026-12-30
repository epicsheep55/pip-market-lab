"""Synthetic fixtures only. Python 3.12 -B -I -S."""
import json
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def sale(day, cents, hour=1, symbol="ZEC"):
    net = D(cents) / 100
    return dict(symbol=symbol, entry=f"2026-09-{day:02}T01:00Z",
                exit=f"2026-09-{day + 1:02}T{hour:02}:00Z",
                credit=str(D(".50") + net), debit=".50", net=str(net))


def key(rule, feed="kucoin", micro="0", window="full"):
    return rule, window, feed, micro


rules = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
cases = {key(rule, feed, micro): [] for rule in rules for feed in ("kucoin", "binance") for micro in ("0", "200")}
cases[key("daily")] = [sale(1, 10), sale(3, 20), sale(5, 3), sale(7, -8), sale(9, 0), sale(11, 4, symbol="ETH")]
cases[key("r25")] = [sale(1, 12), sale(3, 5, 0), sale(5, -2), sale(7, 10), sale(9, 1)]
cases[key("r27")] = [sale(1, 3), sale(5, 7, symbol="BTC")]
cases[key("r29", feed="binance")] = [sale(5, 2)]
cases[key("r31", micro="200")] = [sale(5, 7)]
cases[key("r35", window="restart")] = [sale(5, 4)]
out = json.loads(json.dumps(analyze(cases)))
one = out["daily|full|kucoin|0"]
assert len(out) == 36 and all("restart" not in k for k in out)
assert one["zec_n"] == 5 and one["winners"] == 3
assert one["shared_entries"] == 2 and one["shared_endpoints"] == 1
assert D(one["shared_entry_gain"]) == D(".30") and D(one["shared_endpoint_gain"]) == D(".10")
assert D(one["unshared_win_gain"]) == D(".03") and D(one["unshared_endpoint_win_gain"]) == D(".23")
assert D(one["zec_net"]) == D(".25") and D(one["zec_without_shared_entries"]) == D("-.05")
assert D(one["zec_without_shared_endpoints"]) == D(".15")
assert D(one["cash_without_shared_entries"]) == D("7.99") and D(one["cash_without_shared_endpoints"]) == D("8.19")
assert D(out["r25|full|kucoin|0"]["shared_entry_gain"]) == D(".17")
assert out["r29|full|binance|0"]["shared_entries"] == out["r31|full|kucoin|200"]["shared_entries"] == 0
assert out["r43|full|binance|200"]["cash_without_shared_entries"] == "8"
assert analyze(dict(reversed(list(cases.items())))) == out
for bad in ([sale(1, 2), sale(1, 3)], [dict(sale(1, 2), net="9")], [dict(sale(1, 2), exit="")]):
    try:
        analyze({key("daily"): bad})
    except ValueError:
        continue
    raise AssertionError("Malformed sale admitted")
print("12 comparison checks and 3 rejection checks passed")
