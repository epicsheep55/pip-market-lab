"""PIP-421. Read-only independent quantity oracle. Integer arithmetic only."""
import csv
import hashlib
import io
import json
from math import gcd
from pathlib import Path

HERE = Path(__file__).resolve().parent
D, REQUESTED, MAX_REPORTED = 10_000, 74, 75
LIMIT, U64 = 20_000, (1 << 64) - 1
FIELDS = ("reported_bps", "prior_9925", "floor_9926", "floor_9926_and_b_le_74",
          "prior_9925_and_b_le_74")


def endpoint_count(o, b, floor):
    """Independent interval in m. Both endpoints of the tolerance are open."""
    center = o * (D - b)
    lo = max(1, (center-D)//D + 1, (floor*o + D-1)//D)
    hi = min(o, (center+D-1)//D)
    return max(0, hi-lo+1)


def per_rate(b):
    old = new = 0
    for o in range(1, LIMIT + 1):
        # Instead count integer shortfalls d = o - m. A fractional center
        # has two neighbors, an integral center just one (strict tolerance).
        q, r = divmod(b*o, D)
        cap75, cap74 = MAX_REPORTED*o//D, REQUESTED*o//D
        # 0 <= q, and cap75 < o means every retained m is positive.
        a = int(q <= cap75) + int(r != 0 and q+1 <= cap75)
        z = int(q <= cap74) + int(r != 0 and q+1 <= cap74)
        assert a == endpoint_count(o, b, 9925)
        assert z == endpoint_count(o, b, 9926)
        assert 0 <= z <= a <= 2
        old += a
        new += z
    return b, old, new, new if b <= REQUESTED else 0, old if b <= REQUESTED else 0


def at_requested(n):
    """Exact count for b=74 and n >= D, without iterating to n."""
    assert D <= n <= U64
    period = D // gcd(REQUESTED, D)
    # For 1 <= o < D, discard r=0. Pair o with D-o. Their o+r sums
    # total 2D. Equality occurs exactly at the 24 multiples of 400.
    nonintegral = D - gcd(REQUESTED, D)
    ties = gcd(REQUESTED+1, D) - 1
    assert (nonintegral - ties) % 2 == 0
    misses = (nonintegral - ties)//2
    assert (period, nonintegral, ties, misses) == (5000, 9998, 24, 4987)
    prior = 2*n - n//period - misses
    # Independent direct endpoints through D-1. In the tail every o with
    # nonzero residue contributes two prior minima and a multiple one.
    prefix = sum(endpoint_count(o, REQUESTED, 9925) for o in range(1,D))
    tail = 2*(n-D+1) - (n//period - (D-1)//period)
    assert prefix + tail == prior
    assert all(endpoint_count(o, REQUESTED, 9926) == 1
               for o in (1, 399, 400, 4999, 5000, 5001, D-1, D, D+1, n-1, n))
    return (REQUESTED, prior, n, n, prior)


def calculate():
    rows = [per_rate(b) for b in range(MAX_REPORTED + 1)]
    assert rows[REQUESTED] == at_requested(LIMIT)
    assert rows[0] == (0, LIMIT, LIMIT, LIMIT, LIMIT)
    assert rows[75] == (75, LIMIT, 4988, 0, 0)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows)
    amounts = {key:sum(r[j] for r in rows) for j,key in enumerate(FIELDS) if j}
    return buf.getvalue().encode("ascii"), {
        "reported_rates": len(rows), "outputs_per_rate": LIMIT, "totals": amounts,
        "at_74_through_20000": dict(zip(FIELDS,rows[REQUESTED],strict=True)),
        "at_74_through_u64": dict(zip(FIELDS,at_requested(U64),strict=True)),
        "official_credit": 0, "verified_trades": 0, "live_authority": False,
    }


def check():
    assert __debug__, "Run without optimization to retain every equality check"
    expected, report = calculate()
    assert expected == (HERE / "Counts.csv").read_bytes()
    digest = hashlib.sha256(expected).hexdigest()
    assert (HERE / "SHA256.txt").read_text(encoding="ascii").strip() == digest + "  Counts.csv"
    return dict(report, csv_sha256=digest)


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
