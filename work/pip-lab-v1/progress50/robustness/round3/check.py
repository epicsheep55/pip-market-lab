"""Synthetic chronology and selection checks. Python 3.12 -B."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys


ROOT = Path(__file__).resolve().parent
P50 = ROOT.parents[1]
sys.path.insert(0, str(P50.parent / "teams" / "quantity_hold"))
from replay import TICKERS, features, rank


def pinned(file, digest, method):
    assert sha256(file.read_bytes()).hexdigest() == digest
    return run_path(str(file))[method]


rank_without = pinned(ROOT / "nominations.py",
    "1f8648f8db052aaa8fbaccca0bba9684a761ee620c81e26ef97dbdf878a68184", "rank_without")
manifest = json.loads((P50 / "Freeze.json").read_text(encoding="utf-8"))["rules"]
filters = {k: pinned(P50 / k / "rule.py", manifest[k], "choose")
           for k in ("robustness/omit_jump", "costs/impulse")}


def verify_grid():
    regimes = Counter()
    for signs in product((False, True), repeat=7):
        # Ties are deliberate. The best candidate must not depend on dict order.
        h = {ticker: (100.0,) * 167 + (110.0 if sign else 90.0,)
             for ticker, sign in zip(TICKERS, signs, strict=True)}
        rows = {s: features(p) for s, p in h.items()}
        for omission in TICKERS:
            rises = [s for s in TICKERS if s != omission and h[s][-1] > 100]
            falls = [s for s in TICKERS if s != omission and h[s][-1] < 100]
            expected = min(rises) if len(rises) >= 4 else min(falls) if len(rises) <= 2 else None
            winner, branch, count = rank(rows, exclude=omission)
            assert winner == expected and count == len(rises)
            assert rank_without(rows, omission) == expected
            assert rank_without(dict(reversed(rows.items())), omission) == expected
            regimes[branch] += 1
    assert regimes == {"up": 308, "down": 308, "neutral": 280}
    print("Grid by omission and breadth", regimes, "total", sum(regimes.values()))


def no_second_pick():
    a, b, c, d, e, f, g = TICKERS
    single = (100.0,) * 167 + (120.0,)
    steady = (100.0,) * 144 + tuple(100.0 + i / 4 for i in range(1, 25))
    small = (100.0,) * 167 + (101.0,)
    flat = (100.0,) * 168
    h = {a: single, b: steady, c: small, d: small, e: small, f: flat, g: flat}
    rows = {k: features(v) for k, v in h.items()}
    assert rank_without(rows, g) == rank(rows)[0] == a
    assert rank_without(rows, a) == b
    omit_jump, impulse = filters.values()
    assert omit_jump(h, a) is None and omit_jump(h, b) == b
    assert impulse(h, a) == a and impulse(h, b) == b
    for fn in filters.values():
        assert fn(h, None) is None
    # Four advances out of seven is neutral. Removing a flat peer activates momentum.
    h[e] = flat
    rows[e] = features(flat)
    assert rank(rows)[0] is None and rank_without(rows, g) == a
    assert rank_without(rows, a) is None
    print("Both frozen filters checked separately. Omission changed a neutral review.")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    verify_grid()
    no_second_pick()
