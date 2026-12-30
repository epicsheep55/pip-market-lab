"""Synthetic tests only. Python 3.12 -B -I -S."""
from datetime import datetime, timedelta
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def stamp(h):
    return (datetime(2026, 8, 1) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%MZ")


def sale(feed, d, e, coin="X", pick="", fee="0"):
    return dict(signal=feed, decision=stamp(d), entry=stamp(d + 1), exit=stamp(e),
                symbol=coin, micro=fee, other_pick=pick, active_decision="", root="")


def parts(rows):
    out = analyze(rows)["0"]
    assert out == analyze(rows[::-1])["0"]
    dumps(out, allow_nan=False)
    return [(c["root"], c["size"]) for c in out["components"]]


k, b = "kucoin", "binance"
chain = [sale(k, 0, 12), sale(b, 12, 26, pick="Y"), sale(k, 24, 40)]
assert parts(chain) == [(stamp(0), 3)]  # Exit hour counts, other pick differs or is blank.
assert parts([sale(k, 0, 11), sale(b, 12, 24)]) == [(stamp(0), 1), (stamp(12), 1)]
assert parts([sale(k, 0, 12), sale(b, 0, 12, "Y")]) == [(stamp(0), 2)]
shared = [sale(k, 12, 20), sale(b, 12, 20)]
assert parts(shared) == [] and not analyze(shared)["0"]["all_connected"]
assert parts([sale(k, 0, 10), *shared, sale(b, 24, 28)]) == [(stamp(0), 1), (stamp(24), 1)]
split = [sale(b, 0, 7), sale(k, 0, 25), sale(b, 12, 17), sale(b, 18, 35)]
assert parts(split) == [(stamp(0), 2)]  # Shared unequal exit anchors two unshared members.
both = analyze(chain + [sale(k, 0, 12, fee="200")])
assert both["0"]["largest"] == 3 and both["200"]["largest"] == 1
assert both["0"]["all_connected"] and both["0"]["n_components"] == 1
for bad in ([sale(k, 0, 12), sale(k, 12, 20)], [sale(k, 0, 12)] * 2):
    try:
        analyze(bad)
    except ValueError:
        continue
    raise AssertionError("invalid ledger accepted")
print("9 synthetic scenarios passed")
