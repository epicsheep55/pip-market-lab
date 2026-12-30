import json
import runpy
from decimal import Decimal as D
from pathlib import Path


api = runpy.run_path(str(Path(__file__).with_name("module.py")))


def sale(day, symbol, net, exit_day=None):
    return dict(decision=day+"T00:00Z", entry=day+"T01:00Z", exit=(exit_day or day)+"T01:00Z",
                symbol=symbol, net=net, debit=".60", credit=str(D(".60")+D(net)))


rows = [
    sale("2025-08-02", "ZEC", ".20"), sale("2025-09-02", "BTC", ".20"),
    sale("2025-10-01", "ETH", ".03"), sale("2025-11-02", "SOL", ".05"),
    sale("2025-11-30", "BTC", ".04", "2025-12-01"),
    sale("2025-12-12", "BTC", ".30"), sale("2026-01-02", "XRP", ".05"),
    sale("2026-02-03", "ZEC", "-.10"), sale("2026-02-05", "ETH", "0"),
    sale("2026-03-31", "BTC", ".08", "2026-04-01"),
    sale("2026-04-05", "BTC", "-.15"), sale("2026-06-01", "ZEC", ".14"),
    sale("2026-07-02", "SOL", ".10"), sale("2026-08-02", "ZEC", "-.12"),
    sale("2026-08-10", "SOL", ".15"),
]
rows[4]["exit"] = "2025-12-01T00:00Z"
paths = dict(control=rows, skip=[r for i, r in enumerate(rows) if i not in (5,9,10,13)],
             blocked={"B":"BTC", "C":"BTC", "D":"ZEC"})
empty = dict(control=[], skip=[], blocked=dict.fromkeys("BCD", ""))
cases = {k: [] for k in api["KEYS"]}
replays = {k: empty for k in cases}
key = ("daily", "kucoin", "0")
cases[key], replays[key] = rows, paths
output = json.loads(json.dumps(api["analyze"](cases, replays)))
assert len(output) == 52 and all(set(parts) == set("BCD") for parts in output.values())
b, c, d = (output["daily|kucoin|0"][block] for block in "BCD")
assert b["leader"] == b["current_leader"] == b["retained_source_leader"] == "BTC"
assert D(b["lagged_net"]) == D(".34") and b["source_skipped_n"] == 0
assert b["reversed_coins"] == ["ZEC"] and b["flat_coins"] == ["ETH"] and b["absent_coins"] == ["SOL"]
assert c["leader"] == "BTC" and c["retained_source_leader"] == "XRP"
assert c["current_leader"] == "ZEC" and D(c["lagged_net"]) == D("-.07")
assert c["source_skipped_n"] == 1 and D(c["source_skipped_net"]) == D(".30")
assert d["source_skipped_n"] == 2 and D(d["source_skipped_net"]) == D("-.07")
assert d["leader"] == d["retained_source_leader"] == "ZEC" and d["current_leader"] == "SOL"
assert D(d["lagged_net"]) == D("-.12")
none = output["r55|binance|200"]["C"]
assert none["leader"] == none["current_leader"] == none["retained_source_leader"] == ""
assert none["lagged_net"] == none["source_skipped_net"] == "0"
negative = [sale("2025-10-01", "ETH", "-.09"), sale("2025-11-02", "SOL", "0")]
assert api["compare"](negative, dict(empty, control=negative, skip=negative))["B"]["leader"] == ""

bad = [
    dict(paths, blocked=dict(paths["blocked"], C="XRP")),
    dict(paths, skip=paths["skip"]+[rows[5]]),
    dict(paths, skip=paths["skip"][1:]),
    dict(paths, skip=[dict(paths["skip"][0], net="1")] + paths["skip"][1:]),
    dict(paths, control=rows+rows[:1]),
    dict(paths, control=rows[1:]),
]
for wrong in bad:
    try:
        api["compare"](rows, wrong)
    except ValueError:
        continue
    raise AssertionError("Invalid replay accepted")
print("Nine synthetic scenarios passed across 52 case labels and three block transitions")
