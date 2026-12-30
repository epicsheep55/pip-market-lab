"""Run with Python 3.12 -B -I -S test.py. Synthetic cases only."""
from fractions import Fraction
from math import ceil, floor
from pathlib import Path
from runpy import run_path

assert __debug__
measure = run_path(str(Path(__file__).with_name("rule.py")))["measure"]
cases = 0
for p in (*range(1, 81), 500000, 2**64 - 1):
    target = Fraction(95 * p, 100)
    for fee in (0, 1, 12500, 20000):
        threshold = ceil(target + fee * 2)
        for back in (None, *range(1, 81), p, threshold, threshold + 1):
            got = measure(p, fee, back)
            assert got == {
                "threshold": threshold,
                "ceiling": None if back is None else floor((back - target) / 2),
                "neutral_gap": p - threshold,
                "neutral_ceiling": floor((p - target) / 2),
                "actual_gap": None if back is None else back - threshold,
            }
            if back is not None:
                assert (got["actual_gap"] >= 0) == (fee <= got["ceiling"])
            cases += 1
assert measure(500000, 20000, 500000) == {
    "threshold": 515000, "ceiling": 12500, "neutral_gap": -15000,
    "neutral_ceiling": 12500, "actual_gap": -15000}
assert measure(500000, 0, 474999)["ceiling"] == -1
for index in range(3):
    for invalid in (True, False, "1", 1.0, -1, [], {}, *((None,) if index != 2 else ()),
                    *((0,) if index != 1 else ())):
        args = [1, 0, 1]
        args[index] = invalid
        try:
            measure(*args)
        except ValueError:
            cases += 1
        else:
            raise AssertionError(args)
print(f"{cases}/{cases} synthetic cases passed")
