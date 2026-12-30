"""Independent chart-only selector for a chronological list of retained same-pool reviews."""
from collections import Counter
from fractions import Fraction
from math import isfinite


def _mark(row):
    data = row.get("observed")
    if not isinstance(data, dict):
        return None
    t, p = data.get("observed_at"), data.get("price")
    if any(type(x) not in (int, float) or not isfinite(x) or x <= 0 for x in (t, p)):
        return None
    mark_time = Fraction(str(t))
    decision = Fraction(str(row["at"]))
    if not decision - 90 <= mark_time <= decision:
        return None
    return mark_time, Fraction(str(p))


def select(records, anchor, lo, hi):
    """Return (retained index, numerator, denominator) or None. Never substitute a later mark."""
    counts = Counter(row["at"] for row in records)
    if counts[anchor["at"]] != 1 or not anchor["clean"]:
        return None
    begin = Fraction(str(anchor["at"]))
    for index, row in enumerate(records):
        if not begin + lo <= Fraction(str(row["at"])) <= begin + hi:
            continue
        if counts[row["at"]] != 1 or row["cycle"] <= anchor["cycle"] or not row["clean"]:
            return None
        if row["pool"] != anchor["pool"]:
            raise ValueError("expected one retained pool")
        start, end = _mark(anchor), _mark(row)
        if start is None or end is None or end[0] <= begin:
            return None
        ratio = end[1] / start[1]
        return index, ratio.numerator, ratio.denominator
    return None
