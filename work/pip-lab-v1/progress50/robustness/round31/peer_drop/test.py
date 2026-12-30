"""Run with Python 3.12 -B -I -S. Invented amounts and schedules only."""
import json
from fractions import Fraction as F
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]
rows = [dict(decision=f"2026-01-{i+1:02}T00:00Z", symbol=symbol, net=net)
        for i, (symbol, net) in enumerate([("ZEC", ".12"), ("ZEC", "-.04"),
                                           ("ETH", "-.03"), ("ETH", ".02")])]
selected = [rows[0], rows[2]]


def verify(design, schedules, source=rows, observed=selected):
    n = len(schedules)
    frequency = [sum(i in s for s in schedules) for i in range(len(source))]
    out = json.loads(json.dumps(analyze(source, observed, design, frequency, n)))
    # Enumerate the synthetic schedules directly using rational dollars.
    def totals(coins):
        actual = sum(F(r["net"]) for r in observed if r["symbol"] in coins)
        drawn = sum(F(source[i]["net"]) for schedule in schedules
                    for i in schedule if source[i]["symbol"] in coins)
        return actual, F(drawn, n)

    symbols = {r["symbol"] for r in source}
    actual, mean = totals(symbols)
    assert F(out["observed_net"]) == actual and F(out["mean_net"]) == mean
    for key, coins in [("zec_delta", {"ZEC"}), ("other_delta", symbols - {"ZEC"})]:
        a, b = totals(coins)
        assert F(out[key]) == a - b
    for symbol in symbols:
        a, b = totals({symbol})
        detail = out["by_symbol"][symbol]
        assert F(detail["delta"]) == a - b and F(detail["draw_net_sum"]) == b * n
        assert detail["observed_count"] == sum(r["symbol"] == symbol for r in observed)
        assert F(detail["mean_count"]) == F(sum(source[i]["symbol"] == symbol
                                                for s in schedules for i in s), n)
    return out


count = verify("count", [(0, 1), (2, 3), (0, 3), (0, 1)])
assert not count["counts_match"]
ordered = verify("ordered", [(0, 2), (0, 3), (1, 2), (1, 3)])
assert ordered["counts_match"]
verify("ordered", [(0,), (1,)], rows[2:], [rows[2]])
verify("ordered", [(0, 2)])
thirds = analyze(rows, selected, "ordered", [1, 2, 1, 2], 3)
assert F(thirds["by_symbol"]["ZEC"]["draw_net_sum"]) / 3 == F(1, 75)
assert abs(F(thirds["mean_net"]) - F(1, 60)) < F(1, 10**59)
invalid = [
    (rows, selected, "ordered", [3, 2, 1, 2], 4),
    (rows, selected, "count", [2, 1, 0], 2),
    (rows, selected, "count", [2, 1, 0, 0], 2),
    (rows, selected, "count", [3, 0, 1, 0], 2),
    (rows, selected, "count", [1, -1, 2, 2], 2),
    (rows, selected, "count", [0, 0, 0, 0], 0),
    (rows, selected, "wrong", [1, 0, 1, 0], 1),
    (rows, selected * 2, "count", [1, 1, 1, 1], 1),
    (rows, [dict(rows[0], net=".13")], "count", [1, 0, 0, 0], 1),
    (rows + [rows[0]], selected, "count", [1, 0, 1, 0, 0], 1),
]
for args in invalid:
    try:
        analyze(*args)
    except ValueError:
        continue
    raise AssertionError("Invalid input admitted")
print(f"Passed 5 synthetic comparisons and {len(invalid)} rejection checks")
