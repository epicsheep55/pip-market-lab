"""Reproduce the pinned filter's false positive with synthetic closes only."""
from fractions import Fraction
from pathlib import Path
import sys

from rule import choose

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "teams" / "quantity_hold"))
from replay import TICKERS, features, rank


for shift in (-1, 0, 1):
    last = (160, 70, 95, 105, 110, 120 + shift, 150)
    history = {s: (100.0,) * 167 + (float(p),) for s, p in zip(TICKERS, last, strict=True)}
    winner, regime, rising = rank({s: features(h) for s, h in history.items()})
    assert (winner, regime, rising) == ("BNB", "up", 5)
    # Compute all six omissions exactly, independently of sorting the returns.
    returns = [Fraction(p - 100, 100) for p in last[1:]]
    sums = [sum(returns[:i] + returns[i + 1:]) for i in range(6)]
    assert min(sums) == sums[-1] == Fraction(shift, 100)
    exact = winner if all(s > 0 for s in sums) else None
    observed = choose(history, winner)
    residual = sum((p - 100.0) / 100.0 for p in last[1:-1])
    print(f"XRP={last[-2]} winner={winner} rising={rising}/7 exact_sum={min(sums)} "
          f"float_sum={residual!r} exact_pick={exact} observed_pick={observed}")
    assert (observed != exact) == (shift == 0)
    if shift == 0:
        assert residual > 0 and observed == "BNB" and exact is None
