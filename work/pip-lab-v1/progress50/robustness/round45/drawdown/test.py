"""Synthetic panel tests only. Run with Python 3.12 -B -I -S."""
from decimal import Decimal
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze

rules = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")


def sale(day, exit_hour, sign, coin="ZEC"):
    date = f"2026-08-{day:02}"
    net = Decimal(sign) / 100
    return dict(decision=date + "T00:00Z", symbol=coin, entry=date + "T01:00Z",
                exit=date + f"T{exit_hour:02}:00Z", net=str(net), debit=".50",
                credit=str(Decimal(".50") + net))


cases = {}
for i, rule in enumerate(rules):
    cases[rule, "full", "kucoin", "0"] = [
        sale(1, 6, 1),                           # Nine wins share one exit.
        sale(2, 6 if i < 4 else 8, 1),           # Nine wins split over two exits.
        sale(3, 6 if i < 4 else 8, i < 4),       # Zero net is nonpositive.
        sale(4, 6, 1 if i == 0 else -1),         # One exit, mixed signs.
        sale(5, 6 + i % 3, -1),                  # Three exits, no gains.
        sale(6, 6, 1, "SOL"),
    ]
    cases[rule, "restart", "kucoin", "0"] = [sale(7, 7, 1)]
    cases[rule, "full", "kucoin", "200"] = [sale(8, 8, -1)] if i else []
    cases[rule, "full", "binance", "0"] = [sale(9, 9, 1)] if i else []
    cases[rule, "full", "binance", "200"] = []

result = analyze(cases)
dumps(result, allow_nan=False)
p = result["kucoin|0"]
assert len(result) == 4 and p["entries"] == 5
assert p["divergent_exits"] == 3 and p["distinct_endpoints"] == 9
assert p["mixed_win"] == 2 and p["mixed_exit_win"] == 1 and p["mixed_same_exit_endpoints"] == 1
assert p["split_winning_entries"] == 1 and p["max_exit_variants"] == 3
assert p["max_identical_exit_wins"] == 9 and p["nine_identical_exit_wins"] == 1
assert p["identical_exit_support"] == dict(zip(map(str, range(10)), (4, 1, 0, 0, 2, 1, 0, 0, 0, 1)))
assert [x["wins"] for x in p["divergent"]] == [9, 4, 0]
assert [x["strongest_identical_exit"] for x in p["divergent"]] == [5, 4, 0]
assert result["kucoin|200"]["max_identical_exit_wins"] == 0
assert result["binance|0"]["max_identical_exit_wins"] == 8
assert result["binance|200"]["entries"] == result["binance|200"]["max_exit_variants"] == 0
for invalid in ([sale(1, 6, 1)] * 2, [dict(sale(1, 6, 1), net="0")], [sale(1, 0, 1)]):
    try:
        analyze({("daily", "full", "kucoin", "0"): invalid})
    except ValueError:
        continue
    raise AssertionError("invalid purchase accepted")
print("4 synthetic panels, 9 exact endpoint groups and 3 rejection cases passed")
