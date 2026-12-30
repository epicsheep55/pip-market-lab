"""Check only invented purchases. Run with Python 3.12 -B -I -S."""
import json
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def row(feed, decision, coin, wait, first, final, pair="unshared"):
    net = str(D(final) / 100)
    return dict(signal=feed, execution=feed, decision=decision, symbol=coin, micro="0",
                units=".01", c1="50", o1=str(50 + wait), net=net, pair=pair,
                marks={1: {"gross": str(D(first) / 100)}, 24: {"net": net}})


def cents(values):
    return tuple(D(values[k]) * 100 for k in ("wait", "gross1", "net24"))


aug, sep, common = "2026-08-31T18:00Z", "2026-09-10T12:00Z", "2026-09-20T00:00Z"
rows = [row("binance", aug, "ZEC", 4, 5, -3), row("kucoin", aug, "BTC", 2, -2, 2),
        row("binance", sep, "BTC", -2, 1, 3), row("kucoin", sep, "ZEC", 6, 1, 2),
        row("binance", common, "ZEC", 10, 1, 5, "shared"),
        row("kucoin", common, "ZEC", 7, 3, 1, "shared")]
rows += [dict(r, micro="200") for r in rows[-2:]]
all_results = json.loads(json.dumps(analyze(rows)))
result = all_results["0"]
base, coins, months = result["baseline"], result["by_coin"], result["by_month"]
assert cents(base["unshared"]) == (-6, 7, -4) and cents(base["whole"]) == (-3, 5, 0)
assert cents(coins["ZEC"]["unshared"]) == (-4, 3, 1) and cents(coins["ZEC"]["whole"]) == (-1, 1, 5)
assert cents(coins["BTC"]["whole"]) == (1, 2, -1)
assert cents(coins["ZEC"]["change"]) == (2, -4, 5)
assert coins["ZEC"]["removed"] == {"kucoin": 1, "binance": 1}
assert cents(months["2026-08"]["whole"]) == (-5, -2, 5)
assert cents(months["2026-09"]["whole"]) == (5, 5, -1)
assert all_results["200"]["by_month"] == all_results["200"]["by_coin"] == {}
assert cents(all_results["200"]["baseline"]["whole"]) == (3, -2, 4)
assert analyze(rows[::-1]) == all_results
for bad in (rows + rows[:1], [dict(rows[0], net=".99")], [dict(rows[0], units="0")],
            [dict(rows[0], execution="kucoin")], [dict(rows[0], pair="unknown")]):
    try:
        analyze(bad)
    except ValueError:
        continue
    raise AssertionError("Malformed input admitted")
print("10 comparison checks and 5 rejection checks passed")
