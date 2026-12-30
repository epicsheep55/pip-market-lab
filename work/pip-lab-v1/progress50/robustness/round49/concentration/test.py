import json
import runpy
from decimal import Decimal as D
from pathlib import Path

api = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze = api["analyze"]


def sale(day, symbol, net):
    return dict(exit=day+"T01:00Z", symbol=symbol, net=net, debit=".60",
                credit=str(D(".60")+D(net)))


def supplied(rows):
    cases = {key: [] for key in api["CELLS"]}
    cases["kucoin", "0"] = rows
    return cases


history = [
    sale("2025-08-02", "SOL", ".20"),
    sale("2025-08-03", "ZEC", ".30"),
    sale("2025-08-06", "ZEC", "-.25"),
    sale("2025-11-30", "BTC", ".20"),
    sale("2025-12-01", "ETH", ".24"),
    sale("2026-04-01", "BTC", "-.01"),
    sale("2026-04-02", "ETH", "0"),
    sale("2026-11-30", "SOL", ".000000000001"),
]
history[4]["entry"] = "2025-11-30T01:00Z"
result = json.loads(json.dumps(analyze(supplied(history))))
assert len(result) == 4 and all(len(w) == 13 for w in result.values())
windows = result["kucoin|0"]
assert windows["2025-08"] == dict(coin="BTC", coin_net="0.20", less_coin="0.25", up_coins=3)
assert windows["2025-09"] == dict(coin="ETH", coin_net="0.24", less_coin="0.20", up_coins=2)
assert windows["2025-12"] == dict(coin="ETH", coin_net="0.24", less_coin="0", up_coins=1)
assert windows["2026-04"] == dict(coin="", coin_net="0", less_coin="-0.01", up_coins=0)
assert windows["2026-05"] == dict(coin="", coin_net="0", less_coin="0", up_coins=0)
assert windows["2026-08"] == dict(coin="SOL", coin_net="0.000000000001", less_coin="0", up_coins=1)
assert all(r["coin"] == "" for k, w in result.items() if k != "kucoin|0" for r in w.values())
assert result == analyze(supplied(list(reversed(history))))

cases = supplied([sale("2025-08-02","ZEC",".4"), sale("2025-08-03","ZEC","-.1"),
                  sale("2025-08-04","BTC","-.2")])
r = analyze(cases)["kucoin|0"]["2025-08"]
assert r["coin"] == "ZEC" and r["up_coins"] == 1
assert D(r["coin_net"]) == D("0.3") and D(r["less_coin"]) == D("-0.2")

invalid = [supplied([dict(history[0], **update)]) for update in (
    {"net":"0"}, {"debit":"NaN"}, {"symbol":""}, {"exit":"2025-07-31T23:00Z"},
    {"exit":"2026-12-01T00:00Z"}, {"exit":"2026-06-31T01:00Z"})]
invalid += [supplied([history[0], history[0]]), {}]
for incorrect in invalid:
    try:
        analyze(incorrect)
    except ValueError:
        continue
    raise AssertionError("Invalid ledger accepted")
print(f"{3+len(invalid)} synthetic scenarios passed, covering all 52 window keys")
