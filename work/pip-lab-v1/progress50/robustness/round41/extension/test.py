"""Synthetic calendar and stop checks only."""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
import runpy


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze = m["analyze"]
hour = timedelta(hours=1)


def utc(t):
    return t.strftime("%Y-%m-%dT%H:00Z")


def fixture(day, pick, peers, stops=None):
    stops = stops or {}
    d = datetime(2026, 8, 1) + timedelta(days=day)
    common = dict(feed="kucoin", micro="0", decision=utc(d))
    terms = {}
    for coin in sorted(m["COINS"]):
        term = dict(common, symbol=coin, status="close", entry="", exit="", reason="")
        if coin == pick or coin in peers:
            term.update(status="ok", entry=utc(d + hour), exit=utc(d + (1 + stops.get(coin, 24)) * hour),
                        reason="stop" if coin in stops else "time")
        terms[coin] = term
    return dict(common, restart="1", phase="00", parity=str((day + 1) % 2), category="matched",
                status="ok", symbol=pick, missing="0", unresolved="0", peers=str(len(peers)),
                peer_symbols=" ".join(peers), terms=terms)


def run():
    rows = [fixture(0, "BTC", ["ETH", "ZEC"]), fixture(1, "ZEC", ["ETH"]),
            fixture(2, "ETH", ["ZEC"], {"ETH": 23, "ZEC": 0}), fixture(3, "BTC", ["SOL"])]
    results = analyze(rows[::-1])
    json.dumps(results, allow_nan=False)
    assert len(results) == 64
    case = results["full|kucoin|0|00|all"]
    assert case == results["restart|kucoin|0|00|all"]
    assert case["n"] == 4 and case["holdings"] == 9
    assert case["touches"] == case["same_coin_touches"] == 2
    assert case["constituent_touches"] == 4 and case["bound_touches"] == 3
    assert case["last_stop_bounds"] == 1 and case["stops"] == 2 and case["picked_stops"] == 1
    assert case["min_spacing_hours"] == 24 and not case["overlaps"]
    assert all(r["min_spacing_hours"] == 48 for r in case["strict"].values())
    assert not case["strict_overlaps"] and not case["strict_touches"]
    other = results["full|kucoin|0|00|other"]
    assert other["n"] == 3 and other["stops"] == 2 and not other["touches"]
    disjoint = analyze([rows[0], fixture(1, "SOL", ["TAO"])])["full|kucoin|0|00|all"]
    assert disjoint["touches"] == 1 and disjoint["same_coin_touches"] == 0
    invalid = [rows + rows[:1]]
    for k, v in (("phase", "06"), ("restart", "0"), ("parity", "0"), ("missing", "1"),
                 ("decision", "2026-08-01T00:30Z"), ("decision", "2026-11-30T00:00Z"),
                 ("peer_symbols", "ETH")):
        invalid.append([dict(rows[0], **{k: v})])
    for i, coin, k, v in ((0, "ZEC", "entry", "2026-08-01T00:00Z"),
                          (0, "ETH", "exit", "2026-08-02T02:00Z"),
                          (0, "BTC", "exit", "2026-08-02T00:00Z"),
                          (2, "ETH", "exit", "2026-08-04T01:00Z"),
                          (2, "ZEC", "exit", "2026-08-03T00:00Z"),
                          (0, "BTC", "exit", "2026-08-02T01:01Z"),
                          (0, "SOL", "entry", "2026-08-01T01:00Z")):
        broken = deepcopy(rows[i])
        broken["terms"][coin][k] = v
        invalid.append([broken])
    for bad in invalid:
        try:
            analyze(bad)
        except ValueError:
            continue
        raise AssertionError("accepted malformed calendar")
    print("64 cells, timed and stop bounds, shared and distinct coins, and both parities verified")
    print(len(invalid), "invalid cohorts rejected")


if __name__ == "__main__":
    run()
