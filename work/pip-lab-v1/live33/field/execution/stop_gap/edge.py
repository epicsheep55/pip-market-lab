"""Bound the collector's integer margins without changing a gate or inferring row counts."""
from fractions import Fraction
import json
import math
from pathlib import Path
from runpy import run_path


def check():
    actual = run_path(str(Path(__file__).with_name("audit.py")))["formulas"]()
    base = 1_798_600_000
    q = Fraction(math.ulp(float(base * 1000)))  # rounded-millisecond lattice
    step = 1000 * Fraction(math.ulp(float(base)))  # one seconds-float step in ms
    assert step < q < 2 * step and q == Fraction(1, 4096)
    # X=rounded(1000*deadline), Y=rounded(1000*review), M=floor(X)-ceil(Y).
    # X-floor(X) and ceil(Y)-Y lie in [0,1-q]. Each product error is <=q/2.
    # Hence M-q <= 1000*(deadline-review) <= M+2-q for this epoch.
    assert 1 - q > 0 and -2 + 2 - q < 0

    def evidence(deadline, review):
        buy = deadline - 60
        assert buy + 60 == deadline and buy + 2.1 <= review
        current, now, until = actual(buy, buy + 2.1, review)
        margin = until - now
        raw = 1000 * (Fraction(deadline) - Fraction(review))
        assert margin - q <= raw <= margin + 2 - q
        assert current == (raw >= 0)
        if margin >= 1:
            assert current and raw > 0
        elif margin <= -2:
            assert not current
        if margin == 0 and not current:
            # Monotone multiplication forces both products onto a single integer.
            assert deadline * 1000 == review * 1000 == until and raw == -step
        return margin, (raw > 0) - (raw < 0)

    first, second = 1798600000.0279999, 1798600000.028
    assert math.nextafter(first, math.inf) == second
    assert evidence(base + .029, second) == (1, 1)
    assert {evidence(x, y) for x, y in ((first, second), (first, first), (second, first))} == {
        (0, -1), (0, 0), (0, 1)}
    a, b = base + .02825, base + .02875
    assert {evidence(x, y) for x, y in ((a, b), (a, a), (b, a))} == {
        (-1, -1), (-1, 0), (-1, 1)}
    assert evidence(math.nextafter(first, -math.inf), math.nextafter(second, math.inf)) == (-2, -1)

    # Only the nearest second float to k/1000 and its adjacent floats can map
    # to integer k. Further floats are farther than half the product ULP.
    collisions = []
    for offset in range(1000):
        k = base * 1000 + offset
        near = k / 1000
        candidates = (math.nextafter(near, -math.inf), near, math.nextafter(near, math.inf))
        matching = [x for x in candidates if x * 1000 == k]
        assert 1 <= len(matching) <= 2
        if len(matching) == 2:
            assert evidence(*matching) == (0, -1)
            collisions.append(offset)
    assert (len(collisions), collisions[0]) == (32, 28)
    return dict(synthetic_epoch=base, integer_boundaries=1000, adjacent_float_ties=len(collisions),
                first_offset_ms=collisions[0], max_expired_at_tie_us=float(step * 1000),
                margin_ms={"+1": "current", "0": "ambiguous", "-1": "ambiguous", "-2": "expired"},
                gate_changed=False, fresh_row_count_inferred=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
