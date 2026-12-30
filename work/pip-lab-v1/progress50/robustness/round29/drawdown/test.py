"""Synthetic fixed appointments only. Run with Python 3.12 -B."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import combinations, product
from json import dumps

from module import analyze


def stamp(hour):
    return (datetime(2025, 8, 1) + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%MZ")


def trade(t, net, symbol="SOL", duration=25):
    return dict(decision=stamp(t), symbol=symbol, entry=stamp(t + 1), exit=stamp(t + duration),
                net=str(net), reason="stop" if duration < 25 else "time")


def run(rows, window="full"):
    key = (window, "kucoin", "0")
    result = analyze({key: list(reversed(rows))})["|".join(key)]
    dumps(result, allow_nan=False)
    index = {r["decision"]: r for r in rows}
    for group, item in result.items():
        for suffix in ("", "100"):
            path, net = item["path" + suffix], item["net" + suffix]
            if net is None:
                assert not path and suffix == "100"
                continue
            assert all(b > index[a]["exit"] for a, b in zip(path, path[1:]))
            assert group == "all" or all(index[t]["symbol"] != "ZEC" for t in path)
            assert not suffix or (window == "full" and len(path) >= 100)
            assert sum((D(index[t]["net"]) for t in path), D(0)) == D(net)
    return result


stop = run([trade(0, ".06", duration=6), trade(6, ".02"), trade(12, ".05")])
assert stop["all"]["path"] == [stamp(0), stamp(12)]
assert run([trade(0, "-.01")])["all"]["path"] == []
assert run([])["all"]["net100"] is None
assert run([trade(0, ".01"), trade(6, ".01")])["all"]["path"] == [stamp(6)]

first98 = [trade(i * 30, ".01") for i in range(98)]
t = 98 * 30
fork = [trade(t, ".04"), trade(t + 12, ".10", "ZEC"), trade(t + 30, ".03")]
case = run(first98 + fork)
assert len(case["all"]["path"]) == 99 and D(case["all"]["net"]) == D("1.08")
assert D(case["all"]["net100"]) == D("1.05")
assert case["no_zec"]["path"] == case["all"]["path100"]
assert run(first98 + fork[:2])["all"]["net100"] is None
forced = run(first98 + [trade(t, "-.01"), trade(t + 30, "-.02")])
assert D(forced["all"]["net100"]) == D(".95") and D(forced["all"]["net"]) == D(".98")
extra = first98 + [trade(t + 30 * i, ".01") for i in range(3)]
assert len(run(extra)["all"]["path100"]) == 101
assert run(extra, "restart")["all"]["net100"] is None

# Independent enumeration of every feasible subset of a four-interval tail.
# The 98 independent positive appointments must all be in an optimum.
checked = 0
for gains in product(("-.02", "0", ".03"), repeat=4):
    tail = [trade(t + h, g, coin, duration) for (h, coin, duration), g in zip(
        [(0, "ETH", 6), (6, "ZEC", 25), (12, "SOL", 25), (36, "ETH", 25)], gains)]
    values = run(first98 + tail)
    for group in ("all", "no_zec"):
        allowed = [r for r in tail if group == "all" or r["symbol"] != "ZEC"]
        for suffix, need in (("", 0), ("100", 2)):
            exhaustive = max(D(".98") + sum(D(r["net"]) for r in subset)
                             for n in range(need, len(allowed) + 1)
                             for subset in combinations(allowed, n)
                             if all(b["decision"] > a["exit"] for a, b in zip(subset, subset[1:])))
            assert D(values[group]["net" + suffix]) == exhaustive
            checked += 1
print(f"9 targeted scenarios and {checked} exhaustive objective checks passed")
