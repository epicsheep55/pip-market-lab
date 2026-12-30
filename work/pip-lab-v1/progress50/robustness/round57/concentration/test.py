import json
import runpy
from decimal import Decimal as D
from itertools import product
from pathlib import Path


api = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze = api["analyze"]


def sale(day, symbol, net, hour="00"):
    return dict(exit=f"{day}T{hour}:00Z", symbol=symbol, net=net, debit=".60",
                credit=str(D(".60")+D(net)))


def inputs(rows):
    cases = {k: [] for k in api["CASES"]}
    cases["daily", "kucoin", "0"] = rows
    return cases


rows = [
    sale("2025-08-02", "ZEC", ".35"), sale("2025-08-04", "ZEC", "-.15"),
    sale("2025-11-29", "BTC", ".20"), sale("2025-11-30", "SOL", "-.03"),
    sale("2025-12-01", "ZEC", ".25"), sale("2026-03-29", "ZEC", "-.1"),
    sale("2026-03-30", "XRP", "-.1"), sale("2026-04-01", "ETH", "0"),
    sale("2026-07-31", "ZEC", "-.01", "23"), sale("2026-08-01", "SOL", ".000000000001"),
    sale("2026-11-30", "XRP", "0", "23"),
]
rows[4]["entry"] = "2025-11-30T13:00Z"
output = json.loads(json.dumps(analyze(inputs(rows))))
assert len(output) == 52 and all(set(v) == set("ABCD") for v in output.values())
a, b, c, d = (output["daily|kucoin|0"][block] for block in "ABCD")
assert a["coin"] == "BTC" and a["tie_n"] == 2 and a["retained_up_coins"] == 1
assert D(a["residual"]) == D(".17") and a["up_coins"] == 2 and a["retained_sales"] == 3
assert D(a["by_coin"]["ZEC"]) == D(".2")
assert b["coin"] == "ZEC" and b["coin_sales"] == 2 and b["retained_sales"] == 1
assert D(b["coin_net"]) == D(".15") and D(b["residual"]) == D("-.1")
assert c["coin"] == "" and c["tie_n"] == 0 and c["retained_sales"] == 2
assert c["by_coin"]["ETH"] == "0" and D(c["residual"]) == D("-.01")
assert d["coin"] == "SOL" and d["coin_net"] == "0.000000000001" and d["residual"] == "0"
empty = output["r55|binance|200"]["D"]
assert empty["residual"] == "0" and empty["by_coin"] == {} and empty["retained_sales"] == 0
assert analyze(inputs(rows[::-1])) == output

for values in product(range(-2, 3), repeat=3):
    coins = dict(zip(("SOL", "ZEC", "BTC"), values))
    trades = [(s, D(60), D(60+v), D(v)) for s, v in coins.items()]
    report = api["describe"](trades)
    eligible = sorted((s for s in coins if coins[s] > 0), key=lambda s: (-coins[s], s))
    chosen = eligible[0] if eligible else ""
    assert report["coin"] == chosen
    assert report["retained_up_coins"] == len(eligible[1:])
    assert D(report["residual"]) == sum(v for s,v in coins.items() if s != chosen)
    assert report["tie_n"] == sum(v > 0 and v == max(values) for v in values)

bad = [inputs([dict(rows[0], **issue)]) for issue in (
    dict(exit="2025-07-31T23:00Z"), dict(exit="2026-12-01T00:00Z"),
    dict(exit="2026-04-31T00:00Z"), dict(credit="NaN"), dict(net="1"), dict(symbol=""))]
bad.extend([inputs([rows[0], rows[0]]), {}])
for cases in bad:
    try:
        analyze(cases)
    except ValueError:
        continue
    raise AssertionError("Invalid input accepted")
print("208 synthetic cells, 125 three-coin combinations and 8 invalid inputs checked")
