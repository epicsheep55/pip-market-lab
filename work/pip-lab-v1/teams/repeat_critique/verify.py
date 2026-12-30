"""Independent PIP-119 counter. Inputs are one block of already verified approvals.

No source, clock, importer, wallet or output operations. Grouping is reset on
every call and for every pool. Invalid chronology refuses the entire block.
"""
from bisect import bisect_right
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise


LABELS = ("old", "sol", "unresolved", "ambiguous", "absent")


def _validate(row):
    if type(row) not in (tuple, list) or len(row) != 3:
        raise ValueError("expected time, cycle, notice")
    at, cycle, reason = row
    if type(at) not in (int, float, Decimal, Fraction) or type(cycle) is not int:
        raise ValueError("invalid decision time or cycle")
    if type(reason) is not str or reason not in LABELS:
        raise ValueError("invalid notice label")
    # Interpret the printed decimal exactly. NaN and infinity are invalid.
    return Fraction(str(at)), cycle, reason


def count(pools):
    """Return aggregate counts for one block, without mutating the input."""
    if type(pools) not in (list, tuple):
        raise ValueError("expected a collection of pools")
    pairs = Counter()
    sizes = Counter()
    for pool in pools:
        if type(pool) not in (list, tuple) or not pool:
            raise ValueError("each included pool requires an approval")
        rows = sorted(_validate(row) for row in pool)
        if any(a[0] >= b[0] or a[1] >= b[1] for a, b in pairwise(rows)):
            raise ValueError("ambiguous block chronology")
        times = [row[0] for row in rows]
        start = 0
        while start < len(rows):
            stop = bisect_right(times, times[start] + 120, lo=start + 1)
            sizes[stop - start] += 1
            reason = rows[start][2]
            pairs.update((reason, row[2]) for row in rows[start + 1:stop])
            start = stop
    same = pairs["old", "old"] + pairs["sol", "sol"]
    changed = pairs["old", "sol"] + pairs["sol", "old"]
    return dict(
        approvals=sum(map(len, pools)), pools=len(pools), groups=sizes.total(),
        multi=sizes.total() - sizes[1], max_group=max(sizes, default=0),
        additional=pairs.total(), same=same, changed=changed,
        unknown=pairs.total() - same - changed,
        matrix={a: {b: pairs[a, b] for b in LABELS} for a in LABELS},
    )
