"""Independent PIP-126 count of supplied in-memory watch-only projections."""
from collections import defaultdict
from fractions import Fraction


OUTPUTS = ("starts matched_tier at_floor at_middle at_cap at_other "
           "tie absent backwards unpriced mistimed unknown_scale scale_conflict smaller larger exact "
           "same_input not_larger_input bounded positive exact_tier exact_fit exact_guard").split()
SIZES = {420000: "at_floor", 620000: "at_middle", 820000: "at_cap"}


def _validate(r):
    if (type(r["pool"]) is not int or type(r["t"]) is not Fraction or not 0 <= r["t"] < 7200
            or type(r["cycle"]) is not int or r["cycle"] <= 0 or type(r["guard"]) is not bool):
        raise ValueError("invalid observation")
    if r["scale"] is not None and (type(r["scale"]) is not int or not 0 <= r["scale"] <= 18):
        raise ValueError("invalid decimal count")
    if r["goal"] is not None and (type(r["goal"]) is not int or r["goal"] not in SIZES):
        raise ValueError("invalid tier")
    values = (r["amount"], r["units"], r["back"], r["buy"], r["sell"])
    if all(v is None for v in values):
        return
    if not (all(type(v) is int and v > 0 for v in values[:3]) and
            all(type(v) is Fraction for v in values[3:])):
        raise ValueError("incomplete quote")


def _result(a, times):
    if len(times[a["t"]]) != 1:
        return "tie", None
    lo, hi = a["t"] + 900, a["t"] + 1500
    chosen = min((t for t in times if lo <= t <= hi), default=None)
    if chosen is None:
        return "absent", None
    if len(times[chosen]) != 1:
        return "tie", None
    b = times[chosen][0]
    if b["cycle"] <= a["cycle"]:
        return "backwards", None
    if b["amount"] is None:
        return "unpriced", None
    if b["buy"] <= a["t"] or not lo <= b["sell"] <= hi:
        return "mistimed", None
    if None in (a["scale"], b["scale"]):
        return "unknown_scale", None
    if a["scale"] != b["scale"]:
        return "scale_conflict", None
    if a["units"] == b["units"]:
        return "exact", b
    return ("larger" if b["units"] > a["units"] else "smaller"), b


def totals(rows):
    """One guarded, priced start per pool and one unconditional first visit per start."""
    counts = dict.fromkeys(OUTPUTS, 0)
    pools = defaultdict(lambda: defaultdict(list))
    for row in rows:
        _validate(row)
        pools[row["pool"]][row["t"]].append(row)
    for times in pools.values():
        candidates = (r for t, block in times.items() if t < 5400 for r in block
                      if r["guard"] and r["amount"] is not None)
        first = min(candidates, key=lambda r: (r["t"], r["cycle"]), default=None)
        if first is None:
            continue
        amount = first["amount"]
        matched = amount == first["goal"]
        counts["starts"] += 1
        counts["matched_tier"] += int(matched)
        counts[SIZES.get(amount, "at_other")] += 1
        result, later = _result(first, times)
        counts[result] += 1
        if later is not None:
            counts["same_input"] += int(later["amount"] == amount)
            counts["not_larger_input"] += int(later["amount"] <= amount)
            counts["bounded"] += int(later["back"] <= later["amount"] <= amount)
            if result == "exact":
                counts["positive"] += int(later["back"] > amount)
                counts["exact_tier"] += int(matched)
                counts["exact_fit"] += int(matched and amount in (420000, 620000))
                counts["exact_guard"] += int(later["guard"])
    return counts
