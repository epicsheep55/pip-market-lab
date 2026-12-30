"""Synthetic checks only. Python 3.12 -B -I -S."""
from fractions import Fraction as F
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def row(day, pick, peer, symbol="SOL"):
    return dict(decision=day + "T18:00Z", phase="18", feed="kucoin", micro="0",
                restart=str(int(day >= "2026-08-01")), symbol=symbol,
                picked=F(pick), peer=F(peer), diff=F(pick) - F(peer))


rows = [row("2025-12-31", 1, "1/3"), row("2026-01-01", -1, "2/7"),
        row("2026-07-31", "2/3", "1/5"), row("2026-08-01", 1, "4/3", "ZEC"),
        row("2026-08-02", 2, "1/9"), row("2026-08-31", -3, "-1/9"),
        row("2026-09-01", 1, "2/3", "ZEC")]
unmatched = dict(row("2026-10-01", 1, 1), picked=None, peer=None, diff=None)
out = analyze([unmatched] + rows[::-1])
dumps(out, allow_nan=False)
assert len(out) == 64 and sum(bool(c) for c in out.values()) == 4
checked = 0
for key, cells in out.items():
    window, feed, micro, phase, cohort = key.split("|")
    eligible = [r for r in rows if (window == "full" or r["restart"] == "1")
                and (cohort == "all" or r["symbol"] != "ZEC")
                and (r["feed"], r["micro"], r["phase"]) == (feed, micro, phase)]
    assert set(cells) == {r["decision"][:7] for r in eligible}
    for month, metrics in cells.items():
        for removed in (False, True):
            group = [r for r in eligible if r["decision"].startswith(month) == removed]
            assert metrics["removed" if removed else "n"] == len(group)
            for field in ("picked", "peer", "diff"):
                expected = str(sum(r[field] for r in group) / len(group)) if group else None
                assert metrics[("removed_" if removed else "") + field] == expected
        checked += 1
assert out["restart|kucoin|0|18|other"]["2026-08"]["diff"] is None
assert out["restart|kucoin|0|18|all"]["2026-09"]["removed"] == 1
assert out["restart|kucoin|0|18|all"]["2026-09"]["peer"] == "4/9"
for invalid in (dict(rows[0], diff=F(2)), dict(rows[0], peer=None), dict(rows[0], phase="00")):
    try:
        analyze([invalid])
    except ValueError:
        continue
    raise AssertionError("accepted invalid record")
print("64 cells checked,", checked, "month omissions and 3 invalid records passed")
